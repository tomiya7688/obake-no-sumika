from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import threading
from concurrent.futures import Future
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from .godot_runner import GodotInvocation, prepare_godot_invocation, prepare_godot_invocation_async
from .project_manifest import ProjectManifest

# エンジンが意図的に止めたプロセスのpid（再起動・停止）。終了を見た側が異常終了の画面を出さないために使う
_INTENTIONAL_STOPS: set[int] = set()
_INTENTIONAL_STOPS_LOCK = threading.Lock()


# {
#   "責務": "エンジンが意図的に止めるプロセスのpidを記録する",
#   "処理": "ロック内で _INTENTIONAL_STOPS に pid を入れる",
#   "引数": {"pid": "エンジンが止めるプロセスのID"},
#   "戻り値": [],
#   "副作用": "モジュール内の停止記録を1件増やす"
# }
def mark_intentional_stop(pid: int) -> None:
    """エンジンが止めるpidを記録する。"""
    with _INTENTIONAL_STOPS_LOCK:
        _INTENTIONAL_STOPS.add(pid)


# {
#   "責務": "指定PIDの意図的な停止の記録を1回だけ取り出し、記録を消す",
#   "処理": "ロック内で pid の記録を探し、あれば消してTrueを返す",
#   "引数": {"pid": "終了したプロセスのID"},
#   "戻り値": "意図的な停止ならTrue、勝手に終了したならFalse（bool）",
#   "副作用": "記録があれば削除する"
# }
def consume_intentional_stop(pid: int) -> bool:
    """意図的な停止の記録を1回だけ取り出す。"""
    with _INTENTIONAL_STOPS_LOCK:
        if pid in _INTENTIONAL_STOPS:
            _INTENTIONAL_STOPS.discard(pid)
            return True
        return False


# {
#   "責務": "新しく起動したpidに残っている古い停止記録を消す（pidの再利用で誤判定しないため）",
#   "処理": "ロック内で pid の記録があれば消す",
#   "引数": {"pid": "新しく起動したプロセスのID"},
#   "戻り値": [],
#   "副作用": "古い停止記録を削除する"
# }
def forget_intentional_stop(pid: int) -> None:
    """新しく起動したpidの古い停止記録を消す。"""
    with _INTENTIONAL_STOPS_LOCK:
        _INTENTIONAL_STOPS.discard(pid)


# {
#   責務: [
#     LaunchedProcess: 待たずに監視できる子プロセスと、その診断ログを持つ
#   ]
#   フィールド: [
#     process: 起動した子プロセス
#     log_path: 出力を書いたUTF-8のログファイルのパス
#   ]
# }
@dataclass(frozen=True)
class LaunchedProcess:
    """A non-blocking child and its persistent, UTF-8 diagnostic log."""

    process: subprocess.Popen
    log_path: Path

    # {
    #   責務: [
    #     poll: 子プロセスがまだ動いているかを調べる（待たない）
    #   ]
    #   処理: [
    #     1: Popen.poll を呼ぶ
    #   ]
    #   引数: []
    #   戻り値: [
    #     returncode: 終了していれば終了コード、動作中なら None
    #   ]
    # }
    def poll(self) -> int | None:
        return self.process.poll()

    # {
    #   "責務": "このプロセスがエンジンの再起動・停止で止められたかを返し、記録を消す",
    #   "処理": "pidの停止記録を1回だけ取り出す",
    #   "引数": {},
    #   "戻り値": "エンジンが止めたならTrue、勝手に終了したならFalse（bool）",
    #   "副作用": "停止記録を削除する"
    # }
    def consume_engine_stop(self) -> bool:
        return consume_intentional_stop(self.process.pid)

    # {
    #   責務: [
    #     log_tail: ログの末尾だけを読んで返す（大きなログを全部読まない）
    #   ]
    #   処理: [
    #     1: ファイルの末尾から max_bytes 分だけ読む
    #     2: UTF-8 として読み、不正な文字は置き換える
    #   ]
    #   引数: [
    #     max_bytes: 読む最大バイト数（既定は8192）
    #   ]
    #   戻り値: [
    #     text: ログの末尾の文字列
    #   ]
    # }
    def log_tail(self, max_bytes: int = 8192) -> str:
        # Read only the tail, not an unbounded stream or a blocking PIPE.
        with self.log_path.open("rb") as stream:
            stream.seek(0, os.SEEK_END)
            size = stream.tell()
            stream.seek(max(0, size - max_bytes))
            return stream.read(max_bytes).decode("utf-8", errors="replace")


# {
#   責務: [
#     ProcessLauncher: プロジェクトのスクリプトや Godot ランタイムを、診断ログつきで起動する
#   ]
#   フィールド: [
#     manifest: 起動対象のプロジェクトの定義
#     log_dir: 診断ログの保存先（既定はプロジェクトの tmp/launch_logs）
#   ]
# }
class ProcessLauncher:
    """Launch project scripts or the source Godot runtime with persistent diagnostics."""

    def __init__(self, manifest: ProjectManifest, *, log_dir: Path | None = None) -> None:
        self.manifest = manifest
        self.log_dir = log_dir if log_dir is not None else manifest.root / "tmp" / "launch_logs"

    # {
    #   責務: [
    #     launch_game: プロジェクトの entrypoint（ゲーム）を起動する
    #   ]
    #   処理: [
    #     1: entrypoint を _launch に渡す
    #   ]
    #   引数: []
    #   戻り値: [
    #     launched: 起動したプロセス（LaunchedProcess）
    #   ]
    # }
    def launch_game(self) -> LaunchedProcess:
        return self._launch(self.manifest.entrypoint)

    # {
    #   責務: [
    #     launch_editor: 指定したエディターのスクリプトを起動する
    #   ]
    #   処理: [
    #     1: manifest から editor_id のスクリプトを得る
    #     2: _launch で起動する
    #   ]
    #   引数: [
    #     editor_id: エディターのID
    #   ]
    #   戻り値: [
    #     launched: 起動したプロセス（LaunchedProcess）
    #   ]
    # }
    def launch_editor(self, editor_id: str) -> LaunchedProcess:
        return self._launch(self.manifest.editor(editor_id).script)

    # {
    #   責務: [
    #     launch_godot: 標準プロジェクトを Godot で起動し、終了を待たずに返す
    #   ]
    #   処理: [
    #     1: 標準プロジェクトかを確かめる
    #     2: prepare_godot_invocation で検証と引数の組み立てを同期的に行う
    #     3: watch_content が真なら、ゲーム側の引数（-- の後ろ）の末尾へ --watch-content を足す
    #     4: launch_prepared_godot で起動する
    #   ]
    #   引数: [
    #     executable: Godotの実行ファイル（省略可）
    #     headless: 画面なしで実行するか
    #     test_frames: 終了するフレーム数（省略可）
    #     seed: 乱数の種（省略可）
    #     evaluation_log: 評価ログの出力先（省略可）
    #     watch_content: 起動中に会話データの変更を読み直させるか（プレイテストだけが使う）
    #   ]
    #   戻り値: [
    #     launched: 起動したプロセス（LaunchedProcess）
    #   ]
    # }
    def launch_godot(
        self,
        *,
        executable: Path | None = None,
        headless: bool = False,
        test_frames: int | None = None,
        seed: int | None = None,
        evaluation_log: Path | None = None,
        watch_content: bool = False,
    ) -> LaunchedProcess:
        """Prepare synchronously; then return without waiting for Godot to exit."""
        if self.manifest.project_type != "standard":
            raise ValueError("Godot playtests currently support standard projects only")
        extra: dict[str, Any] = (
            {"evaluation_log": evaluation_log} if evaluation_log is not None else {}
        )
        invocation = prepare_godot_invocation(
            self.manifest.root / "engine_project.json",
            executable=executable,
            headless=headless,
            test_frames=test_frames,
            seed=seed,
            expected_manifest=self.manifest,
            **extra,
        )
        if watch_content:
            invocation = replace(invocation, command=(*invocation.command, "--watch-content"))
        return self.launch_prepared_godot(invocation)

    # {
    #   責務: [
    #     prepare_godot_async: Godot起動の準備を非同期に行い、結果の Future を返す（起動はしない）
    #   ]
    #   処理: [
    #     1: 引数と選択中の定義を渡して prepare_godot_invocation_async を呼ぶ
    #     2: 起動するかどうかは呼び出し側が決める
    #   ]
    #   引数: [
    #     executable: Godotの実行ファイル（省略可）
    #     headless: 画面なしで実行するか
    #     test_frames: 終了するフレーム数（省略可）
    #     seed: 乱数の種（省略可）
    #     evaluation_log: 評価ログの出力先（省略可）
    #   ]
    #   戻り値: [
    #     future: GodotInvocation を持つ Future
    #   ]
    # }
    def prepare_godot_async(
        self,
        *,
        executable: Path | None = None,
        headless: bool = False,
        test_frames: int | None = None,
        seed: int | None = None,
        evaluation_log: Path | None = None,
    ) -> Future[GodotInvocation]:
        """Return preparation status; the caller must explicitly start the game."""
        extra: dict[str, Any] = (
            {"evaluation_log": evaluation_log} if evaluation_log is not None else {}
        )
        return prepare_godot_invocation_async(
            self.manifest.root / "engine_project.json",
            executable=executable,
            headless=headless,
            test_frames=test_frames,
            seed=seed,
            expected_manifest=self.manifest,
            **extra,
        )

    # {
    #   責務: [
    #     launch_prepared_godot: 準備済みの Godot 起動引数で起動する
    #   ]
    #   処理: [
    #     1: 型と選択が準備時から変わっていないか確かめる
    #     2: _launch_command で起動する
    #   ]
    #   引数: [
    #     invocation: 準備済みの GodotInvocation
    #   ]
    #   戻り値: [
    #     launched: 起動したプロセス（LaunchedProcess）
    #   ]
    #   エラー: [
    #     TypeError: 型が違う場合
    #     ValueError: 選択が変わっている場合
    #   ]
    # }
    def launch_prepared_godot(self, invocation: GodotInvocation) -> LaunchedProcess:
        """Start a trusted invocation from the shared preparer for this selection."""
        if not isinstance(invocation, GodotInvocation):
            raise TypeError("Expected a prepared GodotInvocation")
        if self.manifest.project_type != "standard" or invocation.manifest != self.manifest:
            raise ValueError("Prepared Godot selection changed; prepare the project again")
        return self._launch_command(list(invocation.command), "godot")

    def _launch(self, script: Path) -> LaunchedProcess:
        python = Path(sys.executable)
        # The engine may run under pythonw; use the same environment's console
        # interpreter with hidden-window flags so stderr is always available.
        if python.name.lower() == "pythonw.exe":
            console_python = python.with_name("python.exe")
            if console_python.is_file():
                python = console_python
        return self._launch_command([str(python), str(script)], script.stem)

    # {
    #   "責務": "子プロセスを起動し、出力をログファイルへ流す",
    #   "処理": "ログ用の一時ファイルを作り、標準出力とエラーをそれへ向けてPopenする。Windowsだけコンソール窓を出さない",
    #   "引数": {"command": "実行するコマンドと引数", "log_prefix": "ログファイル名の接頭辞"},
    #   "戻り値": "起動したプロセスとログのパスを持つLaunchedProcess",
    #   "エラー": "ログ先の作成や起動に失敗した場合はOSErrorを送出する"
    # }
    def _launch_command(self, command: list[str], log_prefix: str) -> LaunchedProcess:
        self.log_dir.mkdir(parents=True, exist_ok=True)
        env = os.environ.copy()
        env.update(PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
        # Windowsだけ CREATE_NO_WINDOW を付ける。他のOSには存在しないため if 分岐の中で参照する。
        creationflags = 0
        if sys.platform == "win32":
            creationflags = subprocess.CREATE_NO_WINDOW
        with tempfile.NamedTemporaryFile(
            mode="wb", dir=self.log_dir, prefix=f"{log_prefix}-", suffix=".log", delete=False
        ) as log:
            process = subprocess.Popen(
                command,
                cwd=self.manifest.root,
                stdout=log,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                env=env,
                creationflags=creationflags,
            )
            log_path = Path(log.name)
        # Popen duplicated/inherited the file handle. The parent need not keep
        # it open, and output remains available after the engine window closes.
        # 新しいプロセスのpidに古い停止記録が残っていても、今回の終了を停止と誤認しないよう消す
        forget_intentional_stop(process.pid)
        return LaunchedProcess(process, log_path)
