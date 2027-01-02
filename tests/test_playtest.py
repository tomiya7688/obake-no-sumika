"""保存してテストの共通導線が、実際のプロセスで検証・単一起動・再起動を行うことを確認する。"""

from __future__ import annotations

import gc
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
import weakref
from collections.abc import Callable
from concurrent.futures import Future
from pathlib import Path
from typing import Any
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(ROOT))

from tests.tk_support import HAS_TK, TK_SKIP_REASON

if HAS_TK:
    import tkinter as tk

    import conversation_editor
    from engine import playtest_ui
    from engine.main_window import MainWindow
from engine.godot_runner import GodotInvocation, prepare_godot_invocation_async
from engine.launch_monitor import LaunchOrigin
from engine.manifest_loader import load_project_manifest
from engine.playtest import (
    PYTHON,
    TERMINATE_WAIT_SECONDS,
    PlaytestIdentityError,
    PlaytestResult,
    PlaytestService,
    _process_alive,
    _process_identity,
    _terminate,
)
from engine.process_launcher import LaunchedProcess, ProcessLauncher
from engine.project_creator import ProjectCreator
from engine.user_settings import SETTINGS_ENV, SettingsStore, UserSettings
from tests.godot_support import find_test_godot

GODOT = find_test_godot()


def wait_until(condition, timeout: float = 10.0) -> bool:
    """条件が満たされるまで短く待つ。"""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.05)
    return condition()


def record(calls: list[str], name: str) -> bool:
    """呼ばれた順を記録し、成功（True）を返す。"""
    calls.append(name)
    return True


# {
#   "責務": "試遊の子プロセスがログを掴んでいる間は待ち、一時フォルダを確実に片付ける",
#   "処理": "TemporaryDirectory.cleanup を呼び、OSError なら0.25秒間隔で最大10秒再試行する。それでも消せなければ無視して終える",
#   "引数": {"temp": "片付ける tempfile.TemporaryDirectory"},
#   "戻り値": []
# }
def remove_temp_dir(temp: tempfile.TemporaryDirectory) -> None:
    """一時フォルダを片付ける。掴まれている間は短く待ち、最後は無視する。"""
    deadline = time.monotonic() + 10.0
    while True:
        try:
            temp.cleanup()
            return
        except OSError:
            # tempfile の onerror が掴まれたファイルを再度削除しようとして NotADirectoryError
            # (WinError 267) を出すことがあるため、PermissionError に限らず OSError で再試行する
            if time.monotonic() >= deadline:
                shutil.rmtree(temp.name, ignore_errors=True)
                return
            time.sleep(0.25)


def launched_of(result: PlaytestResult) -> LaunchedProcess:
    """起動済みの結果から子プロセスを取り出す（起動していなければ失敗にする）。"""
    assert result.launched is not None, result.message
    return result.launched


# {
#   "責務": "停止の動作を確かめるための短い Python 子プロセスを起動する",
#   "処理": "標準入力を閉じ、標準出力を読める状態で起動する。readyと出力した時点で準備完了とみなす",
#   "引数": {"code": "子プロセスで実行する Python コード"},
#   "戻り値": "起動した subprocess.Popen（テスト終了時に確実に片付ける）"
# }
def spawn_child(code: str) -> subprocess.Popen:
    """停止の確認用の子プロセスを起動し、テスト終了時に必ず片付ける。"""
    child = subprocess.Popen(
        [sys.executable, "-c", code],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        text=True,
    )
    return child


# {
#   "責務": "子プロセスが準備完了を標準出力へ書くのを待ち、その1行を返す",
#   "処理": "標準出力を1行読み、前後の空白を取り除く",
#   "引数": {"child": "spawn_child で起動した子プロセス（標準出力を開いている）"},
#   "戻り値": "読んだ1行（str）。出力が無ければ空文字"
# }
def read_ready(child: subprocess.Popen) -> str:
    """子プロセスの準備完了の行を読む。標準出力を開いていない場合は失敗にする。"""
    assert child.stdout is not None
    return child.stdout.readline().strip()


class PlaytestServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="playtest ")
        self.addCleanup(remove_temp_dir, self.temp)
        self.manifest = ProjectCreator().create_project(Path(self.temp.name), "p", "observation")
        self.service = PlaytestService(self.manifest)
        env = mock.patch.dict(os.environ, {"SDL_VIDEODRIVER": "dummy", "SDL_AUDIODRIVER": "dummy"})
        env.start()
        self.addCleanup(env.stop)
        self.addCleanup(self.stop_running)

    def stop_running(self) -> None:
        pid = self.service.running_pid()
        if pid is not None:
            _terminate(pid)

    def test_valid_project_starts_and_records_the_pid(self) -> None:
        result = self.service.start(PYTHON)
        self.assertEqual(result.status, "started", result.message)
        self.assertFalse(result.restarted)
        pid = launched_of(result).process.pid
        self.assertEqual(self.service.running_pid(), pid)
        self.assertTrue(_process_alive(pid))
        state = json.loads(self.service.state_path.read_text(encoding="utf-8"))
        self.assertEqual(state["pid"], pid)
        self.assertEqual(state["runtime"], PYTHON)
        self.assertEqual(state["identity"], _process_identity(pid))

    def test_starting_again_stops_the_previous_game_and_runs_only_one(self) -> None:
        first = self.service.start(PYTHON)
        self.assertEqual(first.status, "started", first.message)
        first_pid = launched_of(first).process.pid
        second = self.service.start(PYTHON)
        self.assertEqual(second.status, "started", second.message)
        self.assertTrue(second.restarted)
        second_pid = launched_of(second).process.pid
        self.assertNotEqual(first_pid, second_pid)
        launched_of(first).process.wait(timeout=10)
        self.assertFalse(_process_alive(first_pid))
        self.assertTrue(_process_alive(second_pid))
        self.assertEqual(self.service.running_pid(), second_pid)

    def test_validation_errors_block_the_launch_and_leave_the_running_game_alone(self) -> None:
        running = self.service.start(PYTHON)
        self.assertEqual(running.status, "started", running.message)
        pid = launched_of(running).process.pid
        events = self.service.root / "events.json"
        events.write_text("{broken", encoding="utf-8")
        result = self.service.start(PYTHON)
        self.assertEqual(result.status, "blocked")
        self.assertIsNone(result.launched)
        self.assertTrue(any(item.severity == "error" for item in result.diagnostics))
        self.assertTrue(_process_alive(pid))
        self.assertEqual(self.service.running_pid(), pid)

    def test_stale_record_is_ignored_and_removed(self) -> None:
        self.service.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.service.state_path.write_text('{"pid": 2147480000}', encoding="utf-8")
        self.assertIsNone(self.service.running_pid())
        self.assertFalse(self.service.state_path.exists())
        self.service.state_path.write_text("not json", encoding="utf-8")
        self.assertIsNone(self.service.running_pid())

    def test_omitted_runtime_uses_the_first_runtime_of_the_manifest(self) -> None:
        result = self.service.start()
        self.assertEqual(result.status, "started", result.message)
        state = json.loads(self.service.state_path.read_text(encoding="utf-8"))
        self.assertEqual(state["runtime"], PYTHON)

    # {
    #   "責務": "画面の「保存してテスト」「プレイテスト」で Godot が無い時、英語の例外文ではなく日本語の案内を返すことを確かめる",
    #   "処理": [
    #     "1: GODOT_BIN・PATH を空にし、利用者設定を一時ファイルへ向ける（自動検出・利用者設定の両方を確かめる）",
    #     "2: Godot の定義の検査だけを通し、start(GODOT) の結果の文を比べる"
    #   ],
    #   "引数": {},
    #   "戻り値": []
    # }
    def test_missing_godot_gives_japanese_guidance_and_no_env_name(self) -> None:
        settings = Path(self.temp.name) / "settings.json"
        missing = Path(self.temp.name) / "gone" / "Godot.exe"
        cases = {
            "auto": (
                "Godot 4 が見つかりません。エンジンのホームにある「Godot の場所」の「変更」で",
                None,
            ),
            "settings": (
                f"利用者設定の Godot が見つかりません: {missing.resolve()}。エンジンのホームにある「自動検出に戻す」で直せます",
                missing,
            ),
        }
        for name, (expected, saved) in cases.items():
            with self.subTest(kind=name):
                if saved is not None:
                    SettingsStore(settings).save(UserSettings().with_godot_path(str(saved)))
                with (
                    mock.patch.dict(
                        os.environ, {SETTINGS_ENV: str(settings), "PATH": self.temp.name}
                    ),
                    mock.patch("engine.godot_runner.supports_godot_runtime", return_value=True),
                ):
                    os.environ.pop("GODOT_BIN", None)
                    result = self.service.start("godot")
                self.assertEqual(result.status, "failed")
                self.assertIn(expected, result.message)
                self.assertNotIn("GODOT_BIN", result.message)
                self.assertNotIn("not found", result.message)
                self.assertFalse(self.service.state_path.exists())

    def test_a_godot_first_manifest_never_falls_back_to_python(self) -> None:
        manifest = json.loads(self.service.manifest_path.read_text(encoding="utf-8"))
        manifest["runtimes"] = ["godot", "python"]
        self.service.manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        with (
            mock.patch.object(
                ProcessLauncher, "launch_godot", side_effect=FileNotFoundError("Godotがありません")
            ) as godot,
            mock.patch.object(ProcessLauncher, "launch_game") as python,
        ):
            result = self.service.start()
        self.assertEqual(result.status, "failed")
        self.assertIn("Godotがありません", result.message)
        godot.assert_called_once()
        python.assert_not_called()
        self.assertFalse(self.service.state_path.exists())

    # {
    #   "責務": "プレイテストの起動にだけ --watch-content が付くことを確かめる",
    #   "処理": "起動準備と起動を差し替え、プレイテスト・自動実行の指定・通常の起動の引数を比べる",
    #   "引数": {},
    #   "戻り値": []
    # }
    def test_only_an_interactive_godot_playtest_watches_the_content(self) -> None:
        manifest = load_project_manifest(self.manifest)
        invocation = GodotInvocation(("godot", "--", "--content-root", "x"), manifest)
        launched = mock.Mock(process=mock.Mock(pid=2147480000))
        with (
            mock.patch("engine.process_launcher.prepare_godot_invocation", return_value=invocation),
            mock.patch.object(
                ProcessLauncher, "launch_prepared_godot", return_value=launched
            ) as launch,
        ):
            self.assertEqual(self.service.start("godot").status, "started")
            self.assertEqual(
                launch.call_args.args[0].command, (*invocation.command, "--watch-content")
            )
            for options in ({"test_frames": 10}, {"headless": True, "test_frames": 10}):
                PlaytestService(self.manifest, options).start("godot")
                self.assertEqual(launch.call_args.args[0].command, invocation.command)
            ProcessLauncher(manifest).launch_godot()
            self.assertEqual(launch.call_args.args[0].command, invocation.command)

    def test_unknown_runtime_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            self.service.start("flash")

    def discard_child(self, child: subprocess.Popen) -> None:
        """テストが残した子プロセスを止めて片付ける（既に終わっていれば何もしない）。"""
        if child.poll() is None:
            child.kill()
        child.wait(timeout=10)
        if child.stdout is not None:
            child.stdout.close()

    def record_child(self, child: subprocess.Popen) -> None:
        """子プロセスをプレイテストの記録として書く（起動したのと同じ形式にする）。"""
        self.service.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.service.state_path.write_text(
            json.dumps(
                {"pid": child.pid, "runtime": PYTHON, "identity": _process_identity(child.pid)}
            ),
            encoding="utf-8",
        )

    def test_stop_is_false_when_nothing_is_recorded(self) -> None:
        self.assertFalse(self.service.is_running())
        self.assertFalse(self.service.stop())

    def test_stop_terminates_the_recorded_child_and_clears_the_record(self) -> None:
        child = spawn_child("import time; print('ready', flush=True); time.sleep(60)")
        self.addCleanup(self.discard_child, child)
        self.assertEqual(read_ready(child), "ready")
        self.record_child(child)
        self.assertTrue(self.service.is_running())
        self.assertTrue(self.service.stop())
        self.assertIsNotNone(child.wait(timeout=10))
        self.assertFalse(self.service.is_running())
        self.assertFalse(self.service.state_path.exists())

    def test_stop_kills_a_child_that_ignores_terminate(self) -> None:
        code = (
            "import signal, time\n"
            "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
            "print('ready', flush=True)\n"
            "time.sleep(60)\n"
        )
        child = spawn_child(code)
        self.addCleanup(self.discard_child, child)
        self.assertEqual(read_ready(child), "ready")
        self.record_child(child)
        self.assertTrue(self.service.stop())
        self.assertIsNotNone(child.wait(timeout=10))
        self.assertFalse(_process_alive(child.pid))

    def test_a_reused_pid_is_never_terminated(self) -> None:
        """記録の作成時刻と一致しない（PIDが別プロセスに再利用された）なら、何も終了せず記録だけ消す。"""
        child = spawn_child("import time; print('ready', flush=True); time.sleep(60)")
        self.addCleanup(self.discard_child, child)
        self.assertEqual(read_ready(child), "ready")
        self.service.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.service.state_path.write_text(
            json.dumps({"pid": child.pid, "runtime": PYTHON, "identity": "0"}), encoding="utf-8"
        )
        self.assertFalse(self.service.stop())
        self.assertTrue(_process_alive(child.pid))
        self.assertFalse(self.service.state_path.exists())

    def test_a_record_without_identity_is_running_but_never_stopped(self) -> None:
        """識別子の無い旧記録は動いている扱いにするが、停止は要求せず利用者へ知らせる。"""
        child = spawn_child("import time; print('ready', flush=True); time.sleep(60)")
        self.addCleanup(self.discard_child, child)
        self.assertEqual(read_ready(child), "ready")
        self.service.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.service.state_path.write_text(
            json.dumps({"pid": child.pid, "runtime": PYTHON}), encoding="utf-8"
        )
        self.assertTrue(self.service.is_running())
        with self.assertRaises(PlaytestIdentityError):
            self.service.stop()
        self.assertTrue(_process_alive(child.pid))
        result = self.service.start(PYTHON)
        self.assertEqual(result.status, "failed")
        self.assertIsNone(result.launched)
        self.assertTrue(_process_alive(child.pid))

    def test_game_exiting_by_itself_turns_the_state_back_to_stopped(self) -> None:
        child = spawn_child("print('ready', flush=True)")
        self.addCleanup(self.discard_child, child)
        self.assertEqual(read_ready(child), "ready")
        self.record_child(child)
        child.wait(timeout=10)
        self.assertFalse(self.service.is_running())
        self.assertFalse(self.service.stop())

    @unittest.skipUnless(GODOT, "Godot runtime unavailable; set GODOT_BIN")
    def test_godot_runtime_really_runs_the_project(self) -> None:
        # Godot版はかどか・まるの2人を前提にするため、実プロジェクトで確かめる
        service = PlaytestService(
            ROOT / "engine_project.json",
            {"executable": GODOT, "headless": True, "test_frames": 120, "seed": 1},
        )
        self.addCleanup(service.state_path.unlink, missing_ok=True)
        result = service.start()
        self.assertEqual(result.status, "started", result.message)
        self.assertEqual(
            launched_of(result).process.wait(timeout=60), 0, launched_of(result).log_tail()
        )
        self.assertIn("GODOT_SMOKE_OK", launched_of(result).log_tail())


# {
#   "責務": "ワーカースレッドを起動する処理が、起動前に呼び出し側スレッドで循環参照のTk画面を回収することを確かめる",
#   "処理": "自動GCを止めて閉じた画面の循環ゴミを作り、各起動口の直後に回収済みかを確かめる",
#   "フィールド": {}
# }
@unittest.skipUnless(HAS_TK, TK_SKIP_REASON)
class WorkerStartCollectsTkGarbageTests(unittest.TestCase):
    # {
    #   "責務": "自己参照を持つ入れ物に、閉じたTk画面と変数を入れて手放し、GCでしか消えないゴミを作る",
    #   "処理": "Tkを作って変数と一緒に循環参照へ入れ、destroy してから参照を外す",
    #   "引数": [],
    #   "戻り値": {"ref": "閉じた画面への弱参照"}
    # }
    def make_tk_garbage(self) -> weakref.ReferenceType:
        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk を開けません: {error}")
        root.withdraw()
        holder = types.SimpleNamespace(root=root, value=tk.StringVar(master=root))
        holder.me = holder
        root.destroy()
        return weakref.ref(root)

    # {
    #   "責務": "プレイテストの起動・停止とGodot準備の起動口が、戻る前にTkの循環ゴミを回収することを確かめる",
    #   "処理": "サービスを無害な差し替えにし、自動GCを止めたまま起動口を呼んで弱参照が消えることを見る",
    #   "引数": [],
    #   "戻り値": []
    # }
    def test_each_worker_start_collects_on_the_calling_thread(self) -> None:
        self.addCleanup(gc.collect)
        if gc.isenabled():
            self.addCleanup(gc.enable)
        gc.disable()
        missing = ROOT / "no-such-project"
        starts: dict[str, Callable[[], Future[Any]]] = {
            "start": lambda: playtest_ui.start_playtest(missing, PYTHON),
            "stop": lambda: playtest_ui.start_stop_playtest(missing),
            "godot": lambda: prepare_godot_invocation_async(missing / "engine_project.json"),
        }
        with (
            mock.patch.object(PlaytestService, "start", return_value=None),
            mock.patch.object(PlaytestService, "stop", return_value=False),
        ):
            for name, start in starts.items():
                with self.subTest(name):
                    garbage = self.make_tk_garbage()
                    self.assertIsNotNone(garbage())
                    future = start()
                    self.assertIsNone(garbage())
                    future.exception(timeout=10)


@unittest.skipUnless(HAS_TK, TK_SKIP_REASON)
class SaveAndPlaytestTests(unittest.TestCase):
    def setUp(self) -> None:
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk を開けません: {error}")
        self.root.withdraw()
        self.addCleanup(self.destroy_root)
        self.temp = tempfile.TemporaryDirectory(prefix="playtest ")
        self.addCleanup(remove_temp_dir, self.temp)
        manifest = ProjectCreator().create_project(Path(self.temp.name), "p", "observation")
        self.project = manifest.parent
        self.status = tk.StringVar(master=self.root)
        self.launcher = playtest_ui.PlaytestLauncher(self.root, self.project, self.status)

    def destroy_root(self) -> None:
        # テストの中で窓を閉じた後にも呼ばれるため、既に壊れていれば無視する
        try:
            self.root.destroy()
        except tk.TclError:
            pass

    def wait_until_idle(self, timeout: float = 10.0) -> None:
        # UIスレッドのイベントを回しながら、起動の完了（結果の画面化まで）を待つ
        deadline = time.monotonic() + timeout
        while self.launcher.busy:
            if time.monotonic() > deadline:
                self.fail("検証・起動が時間内に終わりませんでした")
            self.root.update()
            time.sleep(0.01)

    def make_blocked_start(
        self, result: object
    ) -> tuple[mock.Mock, threading.Event, threading.Event, threading.Event]:
        # ワーカーの start を release 待ちで止める。
        # entered: ワーカーが待ちに入った印。finished: 待ちから戻った印（release.set() の後にだけ立つ）
        entered = threading.Event()
        finished = threading.Event()
        release = threading.Event()
        service = mock.Mock()

        def start(runtime: str) -> object:
            entered.set()
            released = release.wait(10)
            finished.set()
            if not released:
                raise TimeoutError("release が呼ばれませんでした")
            return result

        service.start.side_effect = start
        return service, entered, finished, release

    def assert_worker_still_waiting(
        self, entered: threading.Event, finished: threading.Event
    ) -> None:
        # release.set() の前に、ワーカーが待ちに入ったまま戻っていないことを確かめる
        self.assertTrue(entered.wait(10), "ワーカーが待ちに入りませんでした")
        self.assertFalse(finished.is_set(), "release の前にワーカーが戻っています")

    def test_failed_save_never_launches(self) -> None:
        with mock.patch.object(playtest_ui, "start_playtest") as start:
            self.launcher.save_and_playtest(lambda: False)
        self.assertFalse(self.launcher.busy)
        start.assert_not_called()

    def test_validation_error_shows_the_diagnostics_and_does_not_launch(self) -> None:
        (self.project / "events.json").write_text("{broken", encoding="utf-8")
        with mock.patch.object(playtest_ui, "show_diagnostics") as shown:
            self.launcher.save_and_playtest(lambda: True)
            self.wait_until_idle()
        shown.assert_called_once()
        self.assertIn("検証エラー", self.status.get())

    def test_the_project_dir_decides_the_target(self) -> None:
        service = mock.Mock()
        service.start.return_value = mock.Mock(status="started", message="ok")
        with mock.patch.object(playtest_ui, "PlaytestService", return_value=service) as cls:
            self.launcher.save_and_playtest(lambda: True)
            self.wait_until_idle()
        cls.assert_called_once_with(self.project / "engine_project.json")
        self.assertEqual(self.status.get(), "ok")

    def test_press_returns_at_once_and_shows_the_status(self) -> None:
        service, entered, finished, release = self.make_blocked_start(
            mock.Mock(status="started", message="ok")
        )
        with mock.patch.object(playtest_ui, "PlaytestService", return_value=service):
            self.launcher.save_and_playtest(lambda: True)
            # 押した直後は、検証・起動の完了を待たずに戻り、状態を出す
            self.assertTrue(self.launcher.busy)
            self.assertEqual(self.status.get(), "検証してプレイテストを起動しています")
            self.assert_worker_still_waiting(entered, finished)
            release.set()
            self.wait_until_idle()
        self.assertTrue(finished.is_set())
        self.assertEqual(self.status.get(), "ok")

    def test_a_second_press_while_running_is_ignored(self) -> None:
        service, entered, finished, release = self.make_blocked_start(
            mock.Mock(status="started", message="ok")
        )
        saves: list[str] = []
        with mock.patch.object(playtest_ui, "PlaytestService", return_value=service) as cls:
            self.launcher.save_and_playtest(lambda: record(saves, "save"))
            self.assert_worker_still_waiting(entered, finished)
            self.launcher.save_and_playtest(lambda: record(saves, "save"))
            self.assertEqual(saves, ["save"])
            self.assertEqual(cls.call_count, 1)
            release.set()
            self.wait_until_idle()
        self.assertEqual(self.status.get(), "ok")

    def test_a_status_changed_while_running_is_not_overwritten(self) -> None:
        service, entered, finished, release = self.make_blocked_start(
            mock.Mock(status="blocked", message="検証エラー", diagnostics=[])
        )
        with (
            mock.patch.object(playtest_ui, "PlaytestService", return_value=service),
            mock.patch.object(playtest_ui, "show_diagnostics") as shown,
        ):
            self.launcher.save_and_playtest(lambda: True)
            self.assert_worker_still_waiting(entered, finished)
            # 起動の途中で別の表示（未保存など）に変わったら、完了時に上書きしない
            self.status.set("未保存の変更があります")
            release.set()
            self.wait_until_idle()
        self.assertEqual(self.status.get(), "未保存の変更があります")
        # 状態表示は残しても、診断の画面は従来どおり出す
        shown.assert_called_once()

    def test_closing_the_window_cancels_the_check_and_discards_the_result(self) -> None:
        service, entered, finished, release = self.make_blocked_start(
            mock.Mock(status="blocked", message="x", diagnostics=[])
        )
        with (
            mock.patch.object(playtest_ui, "PlaytestService", return_value=service),
            mock.patch.object(playtest_ui, "show_diagnostics") as shown,
            mock.patch.object(playtest_ui, "report_start_result") as report,
        ):
            self.launcher.save_and_playtest(lambda: True)
            self.assert_worker_still_waiting(entered, finished)
            after_id = self.launcher._after_id
            future = self.launcher._future
            self.assertIsNotNone(after_id)
            self.assertIsNotNone(future)
            self.assertIn(after_id, self.root.tk.splitlist(self.root.tk.call("after", "info")))
            self.root.destroy()
            self.assertFalse(self.launcher.busy)
            # 予約IDは Tcl 側の予約一覧からも消えている
            self.assertNotIn(after_id, self.root.tk.splitlist(self.root.tk.call("after", "info")))
            release.set()
            self.assertTrue(finished.wait(10))
            assert future is not None
            future.result(timeout=10)
            # 完了後に確認が呼ばれても、結果は画面に出ない
            self.launcher._check()
        report.assert_not_called()
        shown.assert_not_called()

    def test_the_conversation_editor_button_saves_then_launches(self) -> None:
        editor = conversation_editor.ConversationEditor(self.root)
        calls: list[str] = []
        with (
            mock.patch.object(editor, "save", side_effect=lambda: record(calls, "save")),
            mock.patch.object(
                editor._playtest,
                "save_and_playtest",
                side_effect=lambda save: calls.append("run") if save() else None,
            ),
        ):
            editor.save_and_playtest()
        self.assertEqual(calls, ["save", "run"])


# {
#   "責務": "統合エンジンの「プレイテスト（再起動）」が開いているプロジェクトを検証し、1つだけ起動することを確かめる",
#   "処理": "一時プロジェクトを作り、MainWindow._playtest を実際に押す。検証エラー・起動・再起動を順に確認する",
#   "フィールド": {"temp": "一時フォルダー", "root": "非表示のTkルート", "window": "テスト対象の MainWindow"}
# }
@unittest.skipUnless(HAS_TK, TK_SKIP_REASON)
class MainWindowPlaytestTests(unittest.TestCase):
    def setUp(self) -> None:
        # 前のテストの画面（循環参照のTk変数）を、UIスレッドで先に回収しておく。
        # ワーカーの確保で回収が走ると、別スレッドでTclを呼んでしまうため
        gc.collect()
        # cleanup は後から登録したものから順に動くため、これは root.destroy の後に回収する
        self.addCleanup(gc.collect)
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk を開けません: {error}")
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.temp = tempfile.TemporaryDirectory(prefix="playtest ")
        self.addCleanup(remove_temp_dir, self.temp)
        env = mock.patch.dict(os.environ, {"SDL_VIDEODRIVER": "dummy", "SDL_AUDIODRIVER": "dummy"})
        env.start()
        self.addCleanup(env.stop)
        manifest_path = ProjectCreator().create_project(Path(self.temp.name), "p", "observation")
        self.manifest = load_project_manifest(manifest_path)
        self.window = MainWindow(self.root, self.manifest, ProcessLauncher(self.manifest))
        self.addCleanup(self.stop_running)

    def stop_running(self) -> None:
        pid = PlaytestService(self.manifest.root / "engine_project.json").running_pid()
        if pid is not None:
            _terminate(pid)

    def pump_idle(self) -> bool:
        """画面の予約処理を進め、起動の確認が終わったら True を返す。"""
        self.root.update()
        return not self.window._workspace._playtest_futures

    def notice(self, message: str) -> str:
        """起動元（このプロジェクトの名前とパス）を付けた通知の文を返す。"""
        root = self.manifest.root
        return f"{LaunchOrigin(root, self.manifest.name, 'プレイテスト').label()}: {message}"

    def pending_start(self) -> Future[PlaytestResult] | None:
        return self.window._workspace._playtest_futures.get(self.manifest.root)

    def test_button_targets_the_open_project_with_the_selected_runtime(self) -> None:
        done: Future[PlaytestResult] = Future()
        done.set_result(PlaytestResult("started", "ok"))
        with mock.patch.object(playtest_ui, "start_playtest", return_value=done) as start:
            self.window._workspace._playtest()
            self.assertTrue(wait_until(self.pump_idle))
        # テンプレートの定義には runtimes がないため、Python版になる
        start.assert_called_once_with(self.manifest.root, PYTHON)
        self.assertEqual(self.window.status.get(), self.notice("ok"))

    def test_click_starts_once_and_a_second_click_restarts(self) -> None:
        # 標準プロジェクトでもPythonで起動させ、Godotのバイナリに依存しないようにする
        service = PlaytestService(self.manifest.root / "engine_project.json")
        real_start = playtest_ui.start_playtest
        # 再起動で止めた前回分の終了は「異常終了」の画面を出すため、モーダルで止まらないよう差し替える
        with (
            mock.patch.object(
                playtest_ui,
                "start_playtest",
                side_effect=lambda project, runtime: real_start(project, PYTHON),
            ),
            mock.patch("engine.launch_monitor.messagebox"),
        ):
            self.window._workspace._playtest()
            self.assertTrue(wait_until(self.pump_idle))
            first = service.running_pid()
            self.window._workspace._playtest()
            self.assertTrue(wait_until(self.pump_idle))
            second = service.running_pid()
        assert first is not None and second is not None
        self.assertNotEqual(first, second)
        self.assertFalse(_process_alive(first))
        self.assertTrue(_process_alive(second))

    def test_validation_error_does_not_launch_from_the_window(self) -> None:
        (self.manifest.root / "events.json").write_text("{broken", encoding="utf-8")
        with mock.patch.object(playtest_ui, "show_diagnostics") as shown:
            self.window._workspace._playtest()
            self.assertTrue(wait_until(self.pump_idle))
        shown.assert_called_once()
        self.assertIsNone(PlaytestService(self.manifest.root / "engine_project.json").running_pid())

    def test_start_runs_in_a_worker_and_a_second_click_does_not_start_again(self) -> None:
        """起動はワーカーで行い、完了まで押し直しも停止も受け付けない（UIスレッドは止まらない）。"""
        gate = threading.Event()
        self.addCleanup(gate.set)
        calls: list[str] = []

        def slow_start(service: PlaytestService, runtime: str = PYTHON) -> PlaytestResult:
            calls.append(runtime)
            gate.wait(10)
            return PlaytestResult("started", "起動しました")

        with mock.patch.object(PlaytestService, "start", slow_start):
            self.window._workspace._playtest()
            first = self.pending_start()
            assert self.window._workspace._playtest_button is not None
            assert first is not None
            self.assertFalse(first.done())
            self.assertIn("disabled", self.window._workspace._playtest_button.state())
            self.window._workspace._playtest()
            self.window._workspace._stop_playtest()
            self.assertIs(self.pending_start(), first)
            self.assertEqual(self.window._workspace._stop_futures, {})
            gate.set()
            self.assertTrue(wait_until(self.pump_idle))
        self.assertEqual(len(calls), 1)
        self.assertNotIn("disabled", self.window._workspace._playtest_button.state())
        self.assertEqual(self.window.status.get(), self.notice("起動しました"))

    def test_an_unexpected_start_error_is_shown_and_the_button_comes_back(self) -> None:
        def broken_start(service: PlaytestService, runtime: str = PYTHON) -> PlaytestResult:
            raise RuntimeError("検証の途中で失敗")

        with (
            mock.patch.object(PlaytestService, "start", broken_start),
            mock.patch.object(playtest_ui, "messagebox") as box,
        ):
            self.window._workspace._playtest()
            self.assertTrue(wait_until(self.pump_idle))
        box.showerror.assert_called_once()
        self.assertEqual(
            self.window.status.get(), self.notice("プレイテストを起動できませんでした")
        )
        assert self.window._workspace._playtest_button is not None
        self.assertNotIn("disabled", self.window._workspace._playtest_button.state())

    def start_capturing_launches(self, launches: list[tuple[LaunchOrigin, LaunchedProcess]]):
        """Pythonで起動し、起動監視へ渡される（origin, launched）を記録する。"""
        real_start = playtest_ui.start_playtest
        return mock.patch.multiple(
            self.window._monitor,
            watch_launch=lambda origin, launched, announced: launches.append((origin, launched)),
        ), mock.patch.object(
            playtest_ui,
            "start_playtest",
            side_effect=lambda project, runtime: real_start(project, PYTHON),
        )

    def stop_idle(self) -> bool:
        """画面の予約処理を進め、停止の確認が終わったら True を返す。"""
        self.root.update()
        return not self.window._workspace._stop_futures

    def test_restart_does_not_report_the_stopped_previous_game_as_an_error(self) -> None:
        """再起動で前回分を止めても、異常終了の画面は出さず停止の表示にする。"""
        launches: list[tuple[LaunchOrigin, LaunchedProcess]] = []
        window_patch, start_patch = self.start_capturing_launches(launches)
        with window_patch, start_patch, mock.patch("engine.launch_monitor.messagebox") as box:
            self.window._workspace._playtest()
            self.assertTrue(wait_until(self.pump_idle))
            self.window._workspace._playtest()
            self.assertTrue(wait_until(self.pump_idle))
            origin, first = launches[0]
            first.process.wait(timeout=30)
            self.window._monitor.poll_launch(origin, first, announced=False)
        box.showerror.assert_not_called()
        self.assertIn("止めました", self.window.status.get())

    def test_stop_button_does_not_report_the_stopped_game_as_an_error(self) -> None:
        """停止ボタンで止めたゲームは、異常終了の画面を出さない。"""
        launches: list[tuple[LaunchOrigin, LaunchedProcess]] = []
        window_patch, start_patch = self.start_capturing_launches(launches)
        with (
            window_patch,
            start_patch,
            mock.patch("engine.launch_monitor.messagebox") as box,
            mock.patch.object(playtest_ui, "messagebox") as stop_box,
        ):
            self.window._workspace._playtest()
            self.assertTrue(wait_until(self.pump_idle))
            self.window._workspace._stop_playtest()
            # 通常終了と強制終了の各待機に、OSの停止コマンドとTkの通知分を加える。
            self.assertTrue(
                wait_until(self.stop_idle, timeout=2 * TERMINATE_WAIT_SECONDS + 10),
                "停止完了の通知がテストの待機時間内に届きませんでした",
            )
            stop_box.showerror.assert_not_called()
            origin, launched = launches[0]
            launched.process.wait(timeout=30)
            self.window._monitor.poll_launch(origin, launched, announced=False)
        box.showerror.assert_not_called()
        self.assertIn("止めました", self.window.status.get())

    def test_an_unexpected_exit_is_still_reported(self) -> None:
        """エンジンが止めていないプロセスの異常終了は、従来どおり画面に出す。"""
        log = Path(self.temp.name) / "unexpected.log"
        log.write_text("boom\n", encoding="utf-8")
        process = subprocess.Popen([sys.executable, "-c", "import sys; sys.exit(3)"])
        process.wait(timeout=30)
        with mock.patch("engine.launch_monitor.messagebox") as box:
            origin = LaunchOrigin(self.manifest.root, self.manifest.name, "テスト")
            self.window._monitor.poll_launch(origin, LaunchedProcess(process, log), announced=False)
        box.showerror.assert_called_once()

    def test_closing_the_window_cancels_the_pending_start_check(self) -> None:
        gate = threading.Event()
        self.addCleanup(gate.set)

        def slow_start(service: PlaytestService, runtime: str = PYTHON) -> PlaytestResult:
            gate.wait(10)
            return PlaytestResult("started", "起動しました")

        with mock.patch.object(PlaytestService, "start", slow_start):
            self.window._workspace._playtest()
            self.assertTrue(self.window._monitor._check_poll_ids)
            self.window._monitor.cancel_on_destroy(mock.Mock(widget=self.root))
        self.assertEqual(self.window._monitor._check_poll_ids, set())
        self.assertEqual(self.window._monitor._state_poll_ids, set())

    def test_a_result_from_a_previous_project_is_notified_with_its_origin(self) -> None:
        """Aの起動中にホームを経てBを開いても、完了はAの名前とパスを付けて知らせる。"""
        gate = threading.Event()
        self.addCleanup(gate.set)

        def slow_start(service: PlaytestService, runtime: str = PYTHON) -> PlaytestResult:
            gate.wait(10)
            return PlaytestResult("started", "起動しました")

        other = ProjectCreator().create_project(Path(self.temp.name), "other", "observation")
        with mock.patch.object(PlaytestService, "start", slow_start):
            self.window._workspace._playtest()
            self.window.show_home()
            self.window.open_project(other)
            # Bの操作は押せる
            assert self.window._workspace._playtest_button is not None
            self.assertNotIn("disabled", self.window._workspace._playtest_button.state())
            # Aを開き直すと、完了まで起動も停止も押せない
            self.window.open_project(self.manifest.root / "engine_project.json")
            assert self.window._workspace._playtest_button is not None
            assert self.window._workspace._stop_button is not None
            self.assertIn("disabled", self.window._workspace._playtest_button.state())
            self.assertIn("disabled", self.window._workspace._stop_button.state())
            self.window.open_project(other)
            gate.set()
            self.assertTrue(wait_until(self.pump_idle))
        self.assertEqual(self.window.status.get(), self.notice("起動しました"))

    def test_a_result_arriving_at_home_is_notified(self) -> None:
        done: Future[PlaytestResult] = Future()
        with mock.patch.object(playtest_ui, "start_playtest", return_value=done):
            self.window._workspace._playtest()
            self.window.show_home()
            done.set_result(PlaytestResult("failed", "起動できません"))
            with mock.patch.object(playtest_ui, "messagebox") as box:
                self.assertTrue(wait_until(self.pump_idle))
        self.assertEqual(box.showerror.call_args.args[1], self.notice("起動できません"))

    def test_a_stop_finishing_at_home_is_notified(self) -> None:
        done: Future[bool] = Future()
        with mock.patch.object(playtest_ui, "start_stop_playtest", return_value=done):
            self.window._workspace._stop_playtest()
            self.window.show_home()
            done.set_result(True)
            self.assertTrue(wait_until(self.stop_idle))
        self.assertEqual(self.window.status.get(), self.notice("プレイテストを停止しました"))

    def test_stop_in_another_project_does_not_stop_the_first_one(self) -> None:
        other = ProjectCreator().create_project(Path(self.temp.name), "other", "observation")
        service = PlaytestService(self.manifest.root / "engine_project.json")
        with mock.patch("engine.launch_monitor.messagebox"):
            self.window._workspace._playtest()
            self.assertTrue(wait_until(self.pump_idle))
            pid = service.running_pid()
            assert pid is not None
            self.window.show_home()
            self.window.open_project(other)
            self.window._workspace._stop_playtest()
            self.assertTrue(wait_until(self.stop_idle))
        self.assertIn("起動中のプレイテストはありません", self.window.status.get())
        self.assertTrue(_process_alive(pid))

    def test_stop_runs_in_a_worker_and_disables_the_button_until_done(self) -> None:
        """停止はワーカーで行い、完了までボタンを押せず、二重押下も無視する。"""
        gate = threading.Event()

        def slow_stop(service: PlaytestService) -> bool:
            gate.wait(10)
            return False

        def pump() -> bool:
            self.root.update()
            return not self.window._workspace._stop_futures

        with mock.patch.object(PlaytestService, "stop", slow_stop):
            self.window._workspace._stop_playtest()
            first = self.window._workspace._stop_futures[self.manifest.root]
            self.window._workspace._stop_playtest()
            self.assertIs(self.window._workspace._stop_futures[self.manifest.root], first)
            assert self.window._workspace._stop_button is not None
            self.assertIn("disabled", self.window._workspace._stop_button.state())
            gate.set()
            self.assertTrue(wait_until(pump))
        assert self.window._workspace._stop_button is not None
        self.assertNotIn("disabled", self.window._workspace._stop_button.state())
        self.assertEqual(self.window.status.get(), self.notice("起動中のプレイテストはありません"))

    def test_a_failing_state_check_still_schedules_the_next_one(self) -> None:
        """状態確認でOSErrorが出ても、次の確認の予約は必ず続く。"""
        scheduled: list = []

        def fake_after(ms, func):
            scheduled.append(func)
            return f"id{len(scheduled)}"

        with mock.patch.object(self.root, "after", side_effect=fake_after):
            with mock.patch.object(
                playtest_ui, "playtest_running", side_effect=OSError("読めません")
            ):
                self.window._workspace._schedule_playtest_poll()
                with self.assertRaises(OSError):
                    scheduled[-1]()
        self.assertEqual(len(scheduled), 2)


# {
#   "責務": "プロセス生存判定（_process_alive）が、自分の子プロセスの生存と終了を正しく判定することを確かめる",
#   "フィールド": {"なし": "テストケースだけを持つ"}
# }
class ProcessAliveTests(unittest.TestCase):
    """生存判定が、動いている子プロセスと終了済みの子プロセスを区別することを確認する。"""

    def test_live_child_is_alive_and_exited_child_is_not(self) -> None:
        """自分の子プロセスは生存中はTrue、終了・回収後はFalseになる。"""
        child = spawn_child("import time; print('ready', flush=True); time.sleep(60)")
        self.addCleanup(child.kill)
        self.addCleanup(child.wait, 10)
        self.assertEqual(read_ready(child), "ready")
        self.assertTrue(_process_alive(child.pid))
        child.kill()
        child.wait(timeout=10)
        self.assertFalse(_process_alive(child.pid))

    @unittest.skipUnless(sys.platform == "win32", "Windows専用の経路（外部コマンドを使わない）")
    def test_windows_check_does_not_start_an_external_command(self) -> None:
        """Windowsの生存判定は tasklist などの外部コマンドを起動しない。"""
        with mock.patch(
            "engine.playtest.subprocess.run", side_effect=AssertionError("外部コマンド")
        ):
            self.assertTrue(_process_alive(os.getpid()))

    def posix_alive(self, fake_os: types.SimpleNamespace) -> bool:
        """POSIXの分岐を、差し替えたos・sysで実行する（Windows上でもPOSIXの経路を通す）。"""
        fake_sys = types.SimpleNamespace(platform="linux")
        with mock.patch("engine.playtest.sys", fake_sys):
            with mock.patch("engine.playtest.os", fake_os):
                return _process_alive(1234)

    def fake_posix_os(self, waitid, kill) -> types.SimpleNamespace:
        """waitid と kill だけを持つ偽のosを作る。定数は実際のLinuxの値を使う。"""
        return types.SimpleNamespace(
            P_PID=1,
            WEXITED=4,
            WNOHANG=1,
            WNOWAIT=0x1000000,
            waitid=waitid,
            kill=kill,
        )

    def test_posix_own_child_still_running_is_alive(self) -> None:
        """POSIXで自分の子が動いていれば、killを送らずにTrueと判定する。"""

        def no_kill(pid, sig):
            raise AssertionError("killを呼んではならない")

        fake = self.fake_posix_os(lambda *args: None, no_kill)
        self.assertTrue(self.posix_alive(fake))

    def test_posix_own_zombie_child_is_not_alive(self) -> None:
        """POSIXで自分の子が終了済み（ゾンビ）なら、回収せずFalseと判定する。"""

        def no_kill(pid, sig):
            raise AssertionError("ゾンビにkillを送ってはならない")

        fake = self.fake_posix_os(lambda *args: object(), no_kill)
        self.assertFalse(self.posix_alive(fake))

    def test_posix_not_own_child_falls_back_to_kill_check(self) -> None:
        """自分の子でない（ChildProcessError）ときは従来の kill(0) の判定に任せる。"""

        def no_such_process(pid, sig):
            raise ProcessLookupError

        def not_child(*args):
            raise ChildProcessError

        fake = self.fake_posix_os(not_child, no_such_process)
        self.assertFalse(self.posix_alive(fake))


if __name__ == "__main__":
    unittest.main()
