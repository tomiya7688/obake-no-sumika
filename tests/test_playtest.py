"""保存してテストの共通導線が、実際のプロセスで検証・単一起動・再起動を行うことを確認する。"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(ROOT))

from tests.tk_support import HAS_TK, TK_SKIP_REASON

if HAS_TK:
    import tkinter as tk

    import conversation_editor
    from engine import playtest_ui
from engine.playtest import PYTHON, PlaytestResult, PlaytestService, _process_alive, _terminate
from engine.process_launcher import LaunchedProcess
from engine.project_creator import ProjectCreator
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
        self.assertEqual(state, {"pid": pid, "runtime": PYTHON})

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

    def test_unknown_runtime_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            self.service.start("flash")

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


@unittest.skipUnless(HAS_TK, TK_SKIP_REASON)
class SaveAndPlaytestTests(unittest.TestCase):
    def setUp(self) -> None:
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk を開けません: {error}")
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.temp = tempfile.TemporaryDirectory(prefix="playtest ")
        self.addCleanup(remove_temp_dir, self.temp)
        manifest = ProjectCreator().create_project(Path(self.temp.name), "p", "observation")
        self.project = manifest.parent
        self.status = tk.StringVar(master=self.root)

    def test_failed_save_never_launches(self) -> None:
        with mock.patch.object(playtest_ui, "PlaytestService") as service:
            result = playtest_ui.save_and_playtest(
                self.root, self.project, lambda: False, self.status
            )
        self.assertIsNone(result)
        service.assert_not_called()

    def test_validation_error_shows_the_diagnostics_and_does_not_launch(self) -> None:
        (self.project / "events.json").write_text("{broken", encoding="utf-8")
        with mock.patch.object(playtest_ui, "show_diagnostics") as shown:
            result = playtest_ui.save_and_playtest(
                self.root, self.project, lambda: True, self.status
            )
        assert result is not None
        self.assertEqual(result.status, "blocked")
        shown.assert_called_once()
        self.assertIn("検証エラー", self.status.get())

    def test_the_project_dir_decides_the_target(self) -> None:
        service = mock.Mock()
        service.start.return_value = mock.Mock(status="started", message="ok")
        with mock.patch.object(playtest_ui, "PlaytestService", return_value=service) as cls:
            playtest_ui.save_and_playtest(self.root, self.project, lambda: True, self.status)
        cls.assert_called_once_with(self.project / "engine_project.json")
        self.assertEqual(self.status.get(), "ok")

    def test_the_conversation_editor_button_saves_then_launches(self) -> None:
        editor = conversation_editor.ConversationEditor(self.root)
        calls: list[str] = []
        with (
            mock.patch.object(editor, "save", side_effect=lambda: record(calls, "save")),
            mock.patch.object(
                conversation_editor,
                "save_and_playtest",
                side_effect=lambda root, directory, save, status: (
                    calls.append("run") if save() else None
                ),
            ),
        ):
            editor.save_and_playtest()
        self.assertEqual(calls, ["save", "run"])


# {
#   "責務": "Windowsのtasklist出力をUTF-8モードで読んでも落ちないことを確かめる",
#   "フィールド": {"なし": "テストケースだけを持つ"}
# }
class ProcessAliveTests(unittest.TestCase):
    """tasklistのCP932出力（日本語の案内文）を含んでも判定が壊れないことを確認する。"""

    # 日本語Windowsのtasklistが「該当するタスクはありません」を出すときのCP932バイト列
    CP932_NOTICE = "情報: 指定された条件に一致するタスクは実行されていません。\r\n".encode("cp932")

    def run_tasklist(self, raw: bytes, pid: int) -> bool:
        """tasklistの出力rawをUTF-8で復号するsubprocess.runを差し替え、_process_aliveを実行する。"""

        # PYTHONUTF8=1のsubprocessは既定でUTF-8復号する。errors指定が無ければ失敗させる
        def fake_run(args, **kwargs):
            stdout = raw.decode("utf-8", errors=kwargs.get("errors") or "strict")
            return subprocess.CompletedProcess(args, 0, stdout=stdout, stderr="")

        # Windows分岐を通すため、engine.playtestのosだけをnt扱いにする
        fake_os = types.SimpleNamespace(name="nt")
        with mock.patch("engine.playtest.os", fake_os):
            with mock.patch("engine.playtest.subprocess.run", side_effect=fake_run) as run:
                alive = _process_alive(pid)
        self.assertEqual(run.call_args.kwargs.get("errors"), "replace")
        return alive

    def test_undecodable_tasklist_output_does_not_crash(self) -> None:
        """CP932の案内文しか無いとき、例外にならず動いていないと判定する。"""
        self.assertFalse(self.run_tasklist(self.CP932_NOTICE, 1234))

    def test_pid_is_found_even_when_cp932_text_is_present(self) -> None:
        """CP932の案内文が混ざっていても、PIDを含む行があれば動いていると判定する。"""
        line = b"python.exe                  1234 Console                    1    10,000 K\r\n"
        self.assertTrue(self.run_tasklist(line + self.CP932_NOTICE, 1234))


if __name__ == "__main__":
    unittest.main()
