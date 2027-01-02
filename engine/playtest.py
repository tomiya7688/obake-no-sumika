"""保存後のプレイテスト導線（検証→1つだけ起動→再起動）を各エディター共通で提供する。"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .godot_runner import GodotNotFoundError, describe_missing_godot
from .manifest_loader import load_project_manifest
from .process_launcher import LaunchedProcess, ProcessLauncher, mark_intentional_stop
from .project_diagnostics import ERROR, Diagnostic, diagnose_project, summarize

# PYTHON はこのモジュールからも参照できるように再公開する
from .project_manifest import GODOT, RUNTIMES
from .project_manifest import PYTHON as PYTHON

STATE_FILE_NAME = "playtest.json"
TERMINATE_WAIT_SECONDS = 5.0
# Windowsだけにある定数。他の環境では0（指定なし）
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


# {
#   責務: [
#     PlaytestResult: プレイテスト開始の結果を、画面に出せる形で持つ
#   ]
#   フィールド: [
#     status: started（起動した）/ blocked（検証エラーで起動しなかった）/ failed（起動に失敗した）
#     message: 画面に出す1行の説明
#     diagnostics: 検証で見つかった問題
#     launched: 起動した子プロセス（起動しなかった時は None）
#     restarted: 実行中だった前回のプレイテストを止めて起動したか
#   ]
# }
@dataclass(frozen=True)
class PlaytestResult:
    """
    {
      責務: [
        PlaytestResult: プレイテスト開始の結果を、画面に出せる形で保持する
      ]
      フィールド: [
        status: started（起動した）/ blocked（検証エラーで起動しなかった）/ failed（起動に失敗した）
        message: 画面に出す1行の説明
        diagnostics: 検証で見つかった問題
        launched: 起動した子プロセス（起動しなかったときはNone）
        restarted: 実行中だった前回のプレイテストを止めて起動したか
      ]
    }
    """

    status: str
    message: str
    diagnostics: tuple[Diagnostic, ...] = ()
    launched: LaunchedProcess | None = None
    restarted: bool = False


# Win32 APIで使う定数。PROCESS_QUERY_LIMITED_INFORMATIONは作成時刻の取得、SYNCHRONIZEは待機の権限、WAIT_TIMEOUTは「まだ終わっていない」、WAIT_FAILEDは待機の失敗、ERROR_ACCESS_DENIEDはアクセス拒否のエラー番号
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
SYNCHRONIZE = 0x00100000
WAIT_TIMEOUT = 0x00000102
ERROR_ACCESS_DENIED = 5


# {
#   "責務": "プロセスが今も動いているかを判定する（Windows/POSIX共通）",
#   "処理": [
#     "Windowsは外部コマンドを起動せず、SYNCHRONIZE権限で開いたハンドルを待機する。0msの待機がWAIT_TIMEOUTなら動いている（終了コードの値に依存しない）",
#     "POSIXではos.kill(pid, 0)で存在を確認し、ゾンビは動いていないとみなす"
#   ],
#   "引数": {"pid": "確認するプロセスID（int）"},
#   "戻り値": "動いていればTrue、終了済みならFalse（bool）",
#   "エラー": "Windowsでアクセス拒否以外の理由でプロセスを開けない場合は、存在しないとしてFalseを返す"
# }
def _process_alive(pid: int) -> bool:
    """プロセスが今も動いているかを返す（Windows/POSIX共通）。"""
    if sys.platform == "win32":
        # ctypesの型指定はWindowsでだけ存在するため、この分岐の中で行う（他OSの型検査から外す）
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        open_process = kernel32.OpenProcess
        open_process.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        open_process.restype = wintypes.HANDLE
        wait_for_single = kernel32.WaitForSingleObject
        wait_for_single.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        wait_for_single.restype = wintypes.DWORD
        close_handle = kernel32.CloseHandle
        close_handle.argtypes = [wintypes.HANDLE]
        close_handle.restype = wintypes.BOOL

        handle = open_process(SYNCHRONIZE, False, pid)
        if not handle:
            # 権限がないだけで存在するプロセスは動いているとみなす。存在しないPIDは終了済み
            return ctypes.get_last_error() == ERROR_ACCESS_DENIED
        try:
            # 待ち時間0で確かめる。終了していればWAIT_OBJECT_0、動いていればWAIT_TIMEOUT
            return wait_for_single(handle, 0) == WAIT_TIMEOUT
        finally:
            # 成否によらず必ずハンドルを閉じる（開きっぱなしにしない）
            close_handle(handle)
    # POSIX側は else に置き、Windowsの型検査で到達不能扱いにならないようにする
    else:
        # 自分の子なら回収せずに終了を確かめる。waitpidで回収すると Popen が終了コードを失うため WNOWAIT を使う
        if hasattr(os, "waitid"):
            try:
                finished = os.waitid(os.P_PID, pid, os.WEXITED | os.WNOHANG | os.WNOWAIT)
            except ChildProcessError:
                pass  # 自分の子でない場合は下の従来の判定へ進む
            else:
                # None は まだ動いている、値がある は終了済み（ゾンビ含む）
                return finished is None
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        # ゾンビ（終了済みで未回収）は動いていないとみなす
        try:
            status = (
                Path(f"/proc/{pid}/stat").read_text(encoding="utf-8").rsplit(")", 1)[1].split()[0]
            )
        except (OSError, IndexError):
            return True
        return status != "Z"


# {
#   "責務": "指定PIDが終了するまで待つ",
#   "処理": "50ミリ秒間隔で生存を確認し、TERMINATE_WAIT_SECONDS 以内に終わればTrueを返す",
#   "引数": {"pid": "待つプロセスのID"},
#   "戻り値": "期限内に終了していればTrue、残っていればFalse（bool）"
# }
def _wait_for_exit(pid: int) -> bool:
    """プロセスが期限内に終了したかを返す。"""
    deadline = time.monotonic() + TERMINATE_WAIT_SECONDS
    while time.monotonic() < deadline:
        if not _process_alive(pid):
            return True
        time.sleep(0.05)
    return not _process_alive(pid)


# {
#   "責務": "指定PIDのプロセスを止める（まず穏やかに終了を求め、止まらなければ強制終了する）",
#   "処理": [
#     "0: 止める前に意図的な停止として記録し、終了を見た側が異常終了として表示しないようにする",
#     "Windowsはtaskkillを /T（木ごと）で穏やかに要求し、終わらなければ /F で強制終了する。要求自体が失敗した場合は待たずに強制終了する。強制終了後は TERMINATE_WAIT_SECONDS 以内の終了を待つ",
#     "他OSはSIGTERMを送り、止まらなければSIGKILLで強制終了する"
#   ],
#   "引数": {"pid": "止めるプロセスのID"},
#   "戻り値": [],
#   "エラー": "既に終了していたPIDは無視する。強制終了しても残る場合は呼び出し側が生存を確認する"
# }
def _terminate(pid: int) -> None:
    """プロセスを止める。まず穏やかに終了を求め、止まらなければ強制終了する。"""
    mark_intentional_stop(pid)
    # SIGKILLはWindowsに存在しないため、POSIX側を else 分岐に入れて Windows の型検査から外す。
    if sys.platform == "win32":
        graceful = subprocess.run(
            ["taskkill", "/PID", str(pid), "/T"],
            capture_output=True,
            check=False,
            creationflags=NO_WINDOW,
        )
        # 窓を持たないプロセスは穏やかな終了要求が失敗するため、待たずに強制終了へ進む
        if graceful.returncode == 0 and _wait_for_exit(pid):
            return
        subprocess.run(
            ["taskkill", "/PID", str(pid), "/T", "/F"],
            capture_output=True,
            check=False,
            creationflags=NO_WINDOW,
        )
        # TerminateProcess は非同期に効くため、終了するまで待ってから呼び出し側へ返す（直後の生存確認で誤判定しないため）
        _wait_for_exit(pid)
    else:
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            return
        if _wait_for_exit(pid):
            return
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            return
        # SIGKILLは非同期に効くため、終了するまで待ってから呼び出し側へ返す（直後の生存確認で誤判定しないため）
        _wait_for_exit(pid)


# {
#   "責務": "プロセスの作成時刻を、PIDの再利用を見分ける識別子として返す（Windows/Linux）",
#   "処理": [
#     "Windowsは PROCESS_QUERY_LIMITED_INFORMATION で開き、GetProcessTimes の作成時刻（FILETIME）を文字列にする",
#     "Linuxは /proc/<pid>/stat の starttime（22番目の項目）を返す",
#     "他のOSや取得できない場合は None を返す"
#   ],
#   "引数": {"pid": "識別子を知りたいプロセスID（int）"},
#   "戻り値": "作成時刻を表す文字列。取得できなければNone（str | None）",
#   "副作用": "なし（読み取りだけ）"
# }
def _process_identity(pid: int) -> str | None:
    """プロセスの作成時刻を返す。PIDが別のプロセスに再利用されたかを見分けるために使う。"""
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        open_process = kernel32.OpenProcess
        open_process.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        open_process.restype = wintypes.HANDLE
        get_times = kernel32.GetProcessTimes
        time_ptr = ctypes.POINTER(wintypes.FILETIME)
        get_times.argtypes = [wintypes.HANDLE, time_ptr, time_ptr, time_ptr, time_ptr]
        get_times.restype = wintypes.BOOL
        close_handle = kernel32.CloseHandle
        close_handle.argtypes = [wintypes.HANDLE]
        close_handle.restype = wintypes.BOOL

        handle = open_process(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return None
        try:
            created = wintypes.FILETIME()
            exited = wintypes.FILETIME()
            kernel_time = wintypes.FILETIME()
            user_time = wintypes.FILETIME()
            ok = get_times(
                handle,
                ctypes.byref(created),
                ctypes.byref(exited),
                ctypes.byref(kernel_time),
                ctypes.byref(user_time),
            )
            if not ok:
                return None
            return str((created.dwHighDateTime << 32) | created.dwLowDateTime)
        finally:
            close_handle(handle)
    else:
        try:
            text = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
        except OSError:
            return None
        # 「pid (名前) 状態 ...」。名前に ")" が含まれても最後の ")" で分ける。starttime は状態から数えて20番目
        fields = text.rsplit(")", 1)[1].split()
        if len(fields) < 20:
            return None
        return fields[19]


# {
#   "責務": "前回のプレイテストを起動したものだと確かめられないときに送出し、止めずに利用者へ知らせる",
#   "フィールド": {"なし": "メッセージだけを持つ（OSErrorと同じ扱い）"}
# }
class PlaytestIdentityError(OSError):
    """前回のプレイテストを起動したものだと確かめられない、という例外。"""


# {
#   責務: [
#     PlaytestService: 診断で問題がないことを確かめてから、プロジェクトのゲームを1つだけ起動する
#   ]
#   フィールド: [
#     manifest_path: 対象の engine_project.json（取り違え防止のため明示する）
#     godot_options: Godot起動へ渡す追加指定（executable・headless・test_frames・seed）
#     root: マニフェストのあるフォルダー
#     state_path: 起動したプロセスのpidを書く状態記録（tmp 配下）のパス
#   ]
# }
class PlaytestService:
    """
    {
      責務: [
        PlaytestService: 診断で問題がないことを確かめてから、プロジェクトのゲームを1つだけ起動する
        エディターごとに起動処理を持たせず、保存してテスト・再起動の操作を共通にする
      ]
      フィールド: [
        manifest_path: 対象プロジェクトのengine_project.json（取り違え防止のため明示する）
        godot_options: Godot起動へ渡す追加指定（executable・headless・test_frames・seed）
      ]
    }
    """

    def __init__(self, manifest_path: Path, godot_options: dict[str, Any] | None = None) -> None:
        self.godot_options = godot_options or {}
        self.manifest_path = manifest_path.resolve()
        self.root = self.manifest_path.parent
        self.state_path = self.root / "tmp" / STATE_FILE_NAME

    # {
    #   責務: [
    #     running_pid: 前回のプレイテストが今も動いていればそのpidを返す
    #   ]
    #   戻り値: [
    #     pid: 動作中のpid。なければNone（記録も消す）
    #   ]
    #   副作用: [
    #     動いていない記録は削除する
    #   ]
    # }
    def running_pid(self) -> int | None:
        found = self._verified_pid()
        return found[0] if found is not None else None

    # {
    #   責務: [
    #     _verified_pid: 記録されたプレイテストが今も動いていて、記録したものと同じかを確かめる
    #   ]
    #   処理: [
    #     1: 記録のpidが生きていなければ記録を削除して None を返す
    #     2: 作成時刻の識別子が記録と一致すれば確認済みとして返す
    #     3: 識別子が不一致（PID再利用）なら別プロセスなので記録を削除して None を返す（何も終了しない）
    #     4: 識別子が無い旧記録、または今の環境で取得できないときは、動いている扱いで未確認として返す
    #   ]
    #   戻り値: [
    #     found: (pid, 確認済みか) のタプル。記録なし・終了済み・別プロセスなら None
    #   ]
    #   副作用: [
    #     終了済み・別プロセスの記録は削除する
    #   ]
    # }
    def _verified_pid(self) -> tuple[int, bool] | None:
        try:
            record = json.loads(self.state_path.read_text(encoding="utf-8"))
            pid = record.get("pid")
        except (OSError, ValueError, AttributeError):
            return None
        if not (isinstance(pid, int) and not isinstance(pid, bool) and _process_alive(pid)):
            self.state_path.unlink(missing_ok=True)
            return None
        recorded = record.get("identity")
        current = _process_identity(pid)
        if not isinstance(recorded, str) or not recorded or current is None:
            return pid, False
        if current != recorded:
            self.state_path.unlink(missing_ok=True)
            return None
        return pid, True

    # {
    #   責務: [
    #     is_running: このサービスが起動したプレイテストが今動いているかを返す
    #   ]
    #   処理: [
    #     1: running_pid で記録されたpidの生存を確認する（ゲームが自分で終了していれば False）
    #   ]
    #   戻り値: [
    #     running: 動作中ならTrue（bool）
    #   ]
    #   副作用: [
    #     動いていない記録は running_pid と同じく削除する
    #   ]
    # }
    def is_running(self) -> bool:
        return self.running_pid() is not None

    # {
    #   責務: [
    #     stop: このサービスが起動したプレイテストを止める。他のプロセスには触れない
    #   ]
    #   処理: [
    #     1: 記録されたpidが動いていなければ何もせず False を返す
    #     2: _terminate で穏やかに止め、止まらなければ強制終了する
    #     3: まだ生きていれば記録を残して例外にする（表示を「起動中」のまま保つため）
    #     4: 止まったら記録を削除して True を返す
    #   ]
    #   戻り値: [
    #     stopped: 止めたならTrue、止めるプレイテストがなければFalse（bool）
    #   ]
    #   副作用: [
    #     子プロセスを終了させ、tmp/playtest.json を削除する
    #   ]
    #   エラー: [
    #     強制終了しても残った場合は OSError を送出する
    #   ]
    # }
    def stop(self) -> bool:
        found = self._verified_pid()
        if found is None:
            return False
        pid, verified = found
        if not verified:
            # 別のプロセスを止めないよう、確かめられないものには停止を要求しない
            raise PlaytestIdentityError(
                f"前回のプレイテスト（pid {pid}）を起動したものだと確かめられないため止めませんでした。"
                "タスクマネージャーなどで確認して止めてください"
            )
        _terminate(pid)
        if _process_alive(pid):
            raise OSError(f"プレイテストを止められませんでした（pid {pid}）")
        self.state_path.unlink(missing_ok=True)
        return True

    # {
    #   責務: [
    #     start: 検証→（実行中なら停止）→起動までを1回で行い、結果を返す
    #   ]
    #   処理: [
    #     1: プロジェクトを診断し、エラーがあれば起動せず blocked を返す
    #     2: 前回のプレイテストが動いていれば止める（常に最新の1つだけを動かす）
    #     3: 指定ランタイム（省略時は定義の runtimes の先頭）で起動し、pidを記録する。
    #        画面で遊ぶ Godot版（headless・test_frames・evaluation_log なし）には会話の監視を付ける
    #   ]
    #   引数: [
    #     runtime: godot または python。None（省略）なら定義の runtimes の先頭
    #   ]
    #   戻り値: [
    #     result: PlaytestResult
    #   ]
    #   副作用: [
    #     子プロセスを起動し、tmp/playtest.json にpidを書く。前回の子プロセスを止める
    #   ]
    #   エラー: [
    #     起動の失敗は例外にせず failed で返す
    #   ]
    # }
    def start(self, runtime: str | None = None) -> PlaytestResult:
        if runtime is not None and runtime not in RUNTIMES:
            raise ValueError(f"runtime must be one of {RUNTIMES}: {runtime}")
        diagnostics = tuple(diagnose_project(self.manifest_path))
        errors = [item for item in diagnostics if item.severity == ERROR]
        if errors:
            first = errors[0]
            return PlaytestResult(
                "blocked",
                f"検証エラー{len(errors)}件のため起動しません: {first.message}",
                diagnostics,
            )
        try:
            manifest = load_project_manifest(self.manifest_path)
            # 省略時は定義の先頭の方式を使う。起動できなくても別の方式へは切り替えない
            selected = runtime or manifest.runtimes[0]
            launcher = ProcessLauncher(manifest)
            found = self._verified_pid()
            previous: int | None = None
            if found is not None:
                pid, verified = found
                if not verified:
                    # 確かめられない前回分は止めず、新しい起動もしない（別のプロセスを止めないため）
                    return PlaytestResult(
                        "failed",
                        f"前回のプレイテスト（pid {pid}）を起動したものだと確かめられないため、"
                        "止めずに起動を中止しました。タスクマネージャーなどで確認してください",
                        diagnostics,
                    )
                _terminate(pid)
                previous = pid
            # 自動実行（評価・検証）には付けない。結果を変えないため
            watch = not any(
                self.godot_options.get(key) for key in ("headless", "test_frames", "evaluation_log")
            )
            launched = (
                launcher.launch_godot(**self.godot_options, watch_content=watch)
                if selected == GODOT
                else launcher.launch_game()
            )
        except GodotNotFoundError as error:
            # 画面には英語の例外文を出さず、直し方を示す日本語の文にする（CLI は engine_app.py が別に表示する）
            return PlaytestResult(
                "failed", f"起動できませんでした: {describe_missing_godot(error)}", diagnostics
            )
        except (OSError, ValueError) as error:
            return PlaytestResult("failed", f"起動できませんでした: {error}", diagnostics)
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.state_path.write_text(
            json.dumps(
                {
                    "pid": launched.process.pid,
                    "runtime": selected,
                    "identity": _process_identity(launched.process.pid),
                }
            ),
            encoding="utf-8",
        )
        counts = summarize(list(diagnostics))
        note = f"（警告{counts['warning']}件）" if counts.get("warning") else ""
        return PlaytestResult(
            "started",
            f"{'Godot版' if selected == GODOT else 'Python版'}を起動しました{note}",
            diagnostics,
            launched,
            restarted=previous is not None,
        )
