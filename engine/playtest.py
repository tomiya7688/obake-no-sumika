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

from .manifest_loader import load_project_manifest
from .process_launcher import LaunchedProcess, ProcessLauncher
from .project_diagnostics import ERROR, Diagnostic, diagnose_project, summarize

STATE_FILE_NAME = "playtest.json"
GODOT = "godot"
PYTHON = "python"
RUNTIMES = (GODOT, PYTHON)
TERMINATE_WAIT_SECONDS = 5.0
# Windowsだけにある定数。他の環境では0（指定なし）
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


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


# {
#   "責務": "プロセスが今も動いているかを判定する（Windows/POSIX共通）",
#   "処理": [
#     "Windowsではtasklistの出力にPIDが含まれるかを見る",
#     "POSIXではos.kill(pid, 0)で存在を確認し、ゾンビは動いていないとみなす"
#   ],
#   "引数": {"pid": "確認するプロセスID（int）"},
#   "戻り値": "動いていればTrue、終了済みならFalse（bool）"
# }
def _process_alive(pid: int) -> bool:
    """プロセスが今も動いているかを返す（Windows/POSIX共通）。"""
    if os.name == "nt":
        # 日本語Windowsのtasklistは既定でCP932で出力する。UTF-8モードでも落ちないよう
        # 復号できないバイトは置換する（判定に使うのはPIDの数字とASCIIのプロセス名だけ）
        probe = subprocess.run(
            ["tasklist", "/FI", f"PID eq {pid}", "/NH"],
            capture_output=True,
            text=True,
            errors="replace",
            check=False,
            creationflags=NO_WINDOW,
        )
        return str(pid) in probe.stdout
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    # ゾンビ（終了済みで未回収）は動いていないとみなす
    try:
        status = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8").rsplit(")", 1)[1].split()[0]
    except (OSError, IndexError):
        return True
    return status != "Z"


# {
#   "責務": "指定PIDのプロセスを止める",
#   "処理": "Windowsはtaskkillで木ごと強制終了する。他OSはSIGTERMを送り、止まらなければSIGKILLで強制終了する",
#   "引数": {"pid": "止めるプロセスのID"},
#   "戻り値": [],
#   "エラー": "既に終了していたPIDは無視する"
# }
def _terminate(pid: int) -> None:
    """プロセスを止める。まず穏やかに終了を求め、止まらなければ強制終了する。"""
    # SIGKILLはWindowsに存在しないため、POSIX側を else 分岐に入れて Windows の型検査から外す。
    if sys.platform == "win32":
        subprocess.run(
            ["taskkill", "/PID", str(pid), "/T", "/F"],
            capture_output=True,
            check=False,
            creationflags=NO_WINDOW,
        )
    else:
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            return
        deadline = time.monotonic() + TERMINATE_WAIT_SECONDS
        while time.monotonic() < deadline and _process_alive(pid):
            time.sleep(0.05)
        if _process_alive(pid):
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                return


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
        try:
            pid = json.loads(self.state_path.read_text(encoding="utf-8")).get("pid")
        except (OSError, ValueError, AttributeError):
            return None
        if isinstance(pid, int) and not isinstance(pid, bool) and _process_alive(pid):
            return pid
        self.state_path.unlink(missing_ok=True)
        return None

    # {
    #   責務: [
    #     start: 検証→（実行中なら停止）→起動までを1回で行い、結果を返す
    #   ]
    #   処理: [
    #     1: プロジェクトを診断し、エラーがあれば起動せず blocked を返す
    #     2: 前回のプレイテストが動いていれば止める（常に最新の1つだけを動かす）
    #     3: 指定ランタイムで起動し、pidを記録する
    #   ]
    #   引数: [
    #     runtime: godot または python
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
    def start(self, runtime: str = GODOT) -> PlaytestResult:
        if runtime not in RUNTIMES:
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
            launcher = ProcessLauncher(load_project_manifest(self.manifest_path))
            previous = self.running_pid()
            if previous is not None:
                _terminate(previous)
            launched = (
                launcher.launch_godot(**self.godot_options)
                if runtime == GODOT
                else launcher.launch_game()
            )
        except (OSError, ValueError) as error:
            return PlaytestResult("failed", f"起動できませんでした: {error}", diagnostics)
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.state_path.write_text(
            json.dumps({"pid": launched.process.pid, "runtime": runtime}), encoding="utf-8"
        )
        counts = summarize(list(diagnostics))
        note = f"（警告{counts['warning']}件）" if counts.get("warning") else ""
        return PlaytestResult(
            "started",
            f"{'Godot版' if runtime == GODOT else 'Python版'}を起動しました{note}",
            diagnostics,
            launched,
            restarted=previous is not None,
        )
