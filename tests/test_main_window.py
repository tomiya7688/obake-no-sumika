import json
import sys
import tempfile
import time
import unittest
from concurrent.futures import Future
from contextlib import ExitStack
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

PROJECT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_DIR))

from tests.tk_support import require_tk

require_tk()

import tkinter as tk

from engine.godot_runner import GodotInvocation, GodotNotFoundError
from engine.launch_monitor import LaunchOrigin
from engine.main_window import MainWindow
from engine.manifest_loader import load_project_manifest
from engine.process_launcher import ProcessLauncher
from engine.project_creator import ProjectCreator
from engine.project_diagnostics import ERROR, Diagnostic


class TkSupport(unittest.TestCase):
    """Tkのウィンドウを使うテストの共通の補助（テスト自体は持たない）。"""

    def make_root(self):
        root = tk.Tk()
        root.withdraw()
        # Flush theme initialization before creating/destroying another Tcl
        # interpreter; otherwise deferred ttk events can outlive the window.
        root.update_idletasks()
        return root

    def wait_for(self, root, condition):
        deadline = time.monotonic() + 10
        while not condition() and time.monotonic() < deadline:
            root.update()
            time.sleep(0.02)
        self.assertTrue(condition(), "Tk launch monitor did not finish")


class MainWindowTests(TkSupport):
    def test_open_project_switches_launch_target(self):
        root = self.make_root()
        try:
            current = load_project_manifest(PROJECT_DIR / "engine_project.json")
            window = MainWindow(root, current, ProcessLauncher(current))
            with tempfile.TemporaryDirectory() as temp_dir:
                manifest_path = ProjectCreator().create_project(Path(temp_dir), "other")
                window.open_project(manifest_path)

                assert window.manifest is not None and window.launcher is not None
                self.assertEqual(window.manifest.name, "other")
                self.assertEqual(window.manifest.root, manifest_path.parent)
                with patch("engine.process_launcher.subprocess.Popen") as popen:
                    window.launcher.launch_game()
                expected_python = Path(sys.executable)
                if expected_python.name.lower() == "pythonw.exe":
                    expected_python = expected_python.with_name("python.exe")
                self.assertEqual(
                    popen.call_args.args[0],
                    [str(expected_python), str(manifest_path.parent / "game.py")],
                )
                self.assertEqual(popen.call_args.kwargs["cwd"], manifest_path.parent)
        finally:
            root.destroy()

    def make_window(self, root, directory, source):
        script = Path(directory) / "test_game.py"
        script.write_text(source, encoding="utf-8")
        manifest = replace(
            load_project_manifest(PROJECT_DIR / "engine_project.json"),
            root=Path(directory),
            entrypoint=script,
        )
        return MainWindow(root, manifest, ProcessLauncher(manifest))

    def test_immediate_crash_is_not_reported_as_success_and_shows_traceback(self):
        root = self.make_root()
        try:
            with tempfile.TemporaryDirectory() as directory:
                window = self.make_window(root, directory, "raise RuntimeError('起動時の例外')\n")
                statuses = []
                window.status.trace_add("write", lambda *_: statuses.append(window.status.get()))
                with patch("engine.launch_monitor.messagebox.showerror") as error:
                    window._workspace._launch_game()
                    self.assertIn("確認しています", window.status.get())
                    self.wait_for(root, lambda: error.called)
                self.assertTrue(all("起動しました" not in status for status in statuses))
                self.assertIn("異常終了", window.status.get())
                detail = error.call_args.args[1]
                self.assertIn("RuntimeError: 起動時の例外", detail)
                self.assertIn("終了コード: 1", detail)
                self.assertIn(str(Path(directory) / "tmp" / "launch_logs"), detail)
                self.assertEqual(window._monitor._launch_poll_ids, set())
        finally:
            root.destroy()

    def test_normal_quick_exit_is_not_an_error(self):
        root = self.make_root()
        try:
            with tempfile.TemporaryDirectory() as directory:
                window = self.make_window(root, directory, "print('正常終了')\n")
                with patch("engine.launch_monitor.messagebox.showerror") as error:
                    window._workspace._launch_game()
                    self.wait_for(root, lambda: "が終了しました" in window.status.get())
                    error.assert_not_called()
                self.assertEqual(window._monitor._launch_poll_ids, set())
        finally:
            root.destroy()

    def test_keeps_monitoring_after_running_and_after_project_switch(self):
        root = self.make_root()
        try:
            with tempfile.TemporaryDirectory() as directory:
                window = self.make_window(
                    root,
                    directory,
                    "import time\ntime.sleep(1.2)\nraise RuntimeError('実行中の例外')\n",
                )
                original_name = window.manifest.name
                original_root = window.manifest.root
                with patch("engine.launch_monitor.messagebox.showerror") as error:
                    window._workspace._launch_game()
                    self.wait_for(root, lambda: "実行中" in window.status.get())
                    window._set_project(replace(window.manifest, name="別プロジェクト"))
                    self.wait_for(root, lambda: error.called)
                self.assertIn(original_name, error.call_args.args[1])
                self.assertIn(str(original_root), error.call_args.args[1])
                self.assertIn("実行中の例外", error.call_args.args[1])
                self.assertNotIn("別プロジェクト", error.call_args.args[1])
        finally:
            root.destroy()

    def test_spawn_error_is_reported_without_scheduling_poll(self):
        root = self.make_root()
        try:
            manifest = load_project_manifest(PROJECT_DIR / "engine_project.json")
            window = MainWindow(root, manifest, ProcessLauncher(manifest))
            with patch("engine.project_workspace.messagebox.showerror") as error:
                window._workspace._run("ゲーム", lambda: (_ for _ in ()).throw(OSError("起動不可")))
            self.assertIn("起動に失敗", window.status.get())
            self.assertIn("起動不可", error.call_args.args[1])
            self.assertEqual(window._monitor._launch_poll_ids, set())
        finally:
            root.destroy()

    def test_log_read_error_keeps_exit_code_and_log_path(self):
        from unittest.mock import Mock

        root = self.make_root()
        try:
            manifest = load_project_manifest(PROJECT_DIR / "engine_project.json")
            window = MainWindow(root, manifest, ProcessLauncher(manifest))
            launched = Mock(log_path=Path("missing.log"))
            launched.poll.return_value = 7
            launched.log_tail.side_effect = OSError("読取不可")
            launched.consume_engine_stop.return_value = False
            with patch("engine.launch_monitor.messagebox.showerror") as error:
                origin = LaunchOrigin(manifest.root, manifest.name, "ゲーム")
                window._monitor.poll_launch(origin, launched, announced=False)
            self.assertIn("終了コード: 7", error.call_args.args[1])
            self.assertIn("missing.log", error.call_args.args[1])
            self.assertIn("読取不可", error.call_args.args[1])
        finally:
            root.destroy()

    def test_destroy_cancels_pending_callbacks_without_killing_child(self):
        from unittest.mock import Mock

        root = self.make_root()
        manifest = load_project_manifest(PROJECT_DIR / "engine_project.json")
        window = MainWindow(root, manifest, ProcessLauncher(manifest))
        launched = Mock()
        window._workspace._run("ゲーム", lambda: launched)
        self.assertTrue(window._monitor._launch_poll_ids)
        root.destroy()
        self.assertEqual(window._monitor._launch_poll_ids, set())
        launched.process.terminate.assert_not_called()


class FakeGodotLauncher(ProcessLauncher):
    """Godot本体を使わず、準備の結果と起動の呼出しだけを差し替える。"""

    def __init__(self, manifest, future):
        super().__init__(manifest)
        self.future = future
        self.prepare_calls = 0
        self.launched = []

    def prepare_godot_async(self, **_kwargs):
        self.prepare_calls += 1
        return self.future

    def launch_prepared_godot(self, invocation):
        self.launched.append(invocation)
        return FakeLaunched()


class FakeLaunched:
    log_path = Path("fake-godot.log")

    def poll(self):
        return 0

    def log_tail(self, max_bytes=8192):
        return ""

    def consume_engine_stop(self):
        return False


class GodotLaunchTests(TkSupport):
    def make_godot_window(self, root, future):
        manifest = load_project_manifest(PROJECT_DIR / "engine_project.json")
        launcher = FakeGodotLauncher(manifest, future)
        return MainWindow(root, manifest, launcher), launcher

    def invocation(self, manifest):
        return GodotInvocation(command=("godot", "--path", "godot"), manifest=manifest)

    def test_the_bundled_project_offers_both_runtimes_and_selects_godot_first(self):
        root = self.make_root()
        try:
            window, launcher = self.make_godot_window(root, Future())
            self.assertEqual(list(window._workspace._runtime_buttons), ["godot", "python"])
            self.assertEqual(window._workspace._runtime.get(), "godot")
            window._workspace._run_button.invoke()
            self.assertEqual(launcher.prepare_calls, 1)
        finally:
            root.destroy()

    def test_the_run_button_follows_the_selection_and_rebuilding_resets_it(self):
        root = self.make_root()
        try:
            window, launcher = self.make_godot_window(root, Future())
            window._workspace._runtime_buttons["python"].invoke()
            with patch.object(launcher, "launch_game", return_value=FakeLaunched()) as python:
                window._workspace._run_button.invoke()
            python.assert_called_once_with()
            self.assertEqual(launcher.prepare_calls, 0)
            window._set_project(window.manifest)
            self.assertEqual(window._workspace._runtime.get(), "godot")
        finally:
            root.destroy()

    def test_template_project_runs_python_without_a_selector(self):
        from engine.project_creator import ProjectCreator

        root = self.make_root()
        try:
            with tempfile.TemporaryDirectory() as temp_dir:
                project_path = ProjectCreator().create_project(
                    Path(temp_dir), "template_obs", "observation"
                )
                manifest = load_project_manifest(project_path)
                window = MainWindow(root, manifest, FakeGodotLauncher(manifest, Future()))
                self.assertEqual(window._workspace._runtime_buttons, {})
                self.assertEqual(window._workspace._runtime.get(), "python")
        finally:
            root.destroy()

    def test_game_starts_only_after_preparation_finishes(self):
        root = self.make_root()
        try:
            future: Future[GodotInvocation] = Future()
            window, launcher = self.make_godot_window(root, future)
            window._workspace._launch_godot()
            self.assertEqual(window.status.get(), "Godot版を準備しています")
            self.assertTrue(window._workspace._run_button.instate(["disabled"]))
            for _ in range(5):
                root.update()
                time.sleep(0.02)
            self.assertEqual(launcher.launched, [], "準備が終わる前に起動してはいけない")
            future.set_result(self.invocation(window.manifest))
            self.wait_for(root, lambda: "が終了しました" in window.status.get())
            self.assertEqual(len(launcher.launched), 1)
            self.assertTrue(window._workspace._run_button.instate(["!disabled"]))
            self.assertEqual(window._monitor._launch_poll_ids, set())
        finally:
            root.destroy()

    def test_second_click_while_preparing_is_ignored(self):
        root = self.make_root()
        try:
            window, launcher = self.make_godot_window(root, Future())
            window._workspace._launch_godot()
            window._workspace._launch_godot()
            self.assertEqual(launcher.prepare_calls, 1)
        finally:
            root.destroy()

    def test_preparation_failure_is_shown_and_never_falls_back_to_python(self):
        root = self.make_root()
        try:
            future: Future[GodotInvocation] = Future()
            window, launcher = self.make_godot_window(root, future)
            with patch("engine.project_workspace.messagebox.showerror") as error:
                window._workspace._launch_godot()
                future.set_exception(ValueError("Godot 4が見つかりません"))
                self.wait_for(root, lambda: error.called)
            self.assertIn("Godot 4が見つかりません", error.call_args.args[1])
            self.assertEqual(window.status.get(), "Godot版の起動に失敗しました")
            self.assertEqual(launcher.launched, [])
            self.assertTrue(window._workspace._run_button.instate(["!disabled"]))
            # 失敗しても選択と選択肢は変えない
            self.assertEqual(window._workspace._runtime.get(), "godot")
            self.assertEqual(list(window._workspace._runtime_buttons), ["godot", "python"])
        finally:
            root.destroy()

    # {
    #   "責務": "作業画面の「ゲームを実行」で Godot が無い時、英語の例外文ではなく日本語の案内を出し、画面が使い続けられることを確かめる",
    #   "処理": "自動検出・利用者設定の二つの例外を準備の失敗として渡し、案内の文・実行ボタンの有効化・準備の解除を確かめる",
    #   "引数": {},
    #   "戻り値": []
    # }
    def test_missing_godot_in_workspace_shows_japanese_guidance_and_recovers(self):
        missing = Path("gone") / "Godot.exe"
        cases = [
            (
                GodotNotFoundError(
                    "Godot 4 not found; set GODOT_BIN or pass --godot-bin", kind="auto"
                ),
                "Godot 4 が見つかりません。エンジンのホームにある「Godot の場所」の「変更」で、実行ファイルを選んでください",
            ),
            (
                GodotNotFoundError(
                    "Godot executable does not exist", kind="settings", path=missing
                ),
                f"利用者設定の Godot が見つかりません: {missing}。エンジンのホームにある「自動検出に戻す」で直せます",
            ),
        ]
        for exc, expected in cases:
            with self.subTest(kind=exc.kind):
                root = self.make_root()
                try:
                    future: Future[GodotInvocation] = Future()
                    window, launcher = self.make_godot_window(root, future)
                    with patch("engine.project_workspace.messagebox.showerror") as error:
                        window._workspace._launch_godot()
                        future.set_exception(exc)
                        self.wait_for(root, lambda: error.called)
                    shown = error.call_args.args[1]
                    self.assertIn(expected, shown)
                    self.assertNotIn("GODOT_BIN", shown)
                    self.assertNotIn("not found", shown)
                    self.assertIsNone(window._workspace._godot_future)
                    self.assertTrue(window._workspace._run_button.instate(["!disabled"]))
                finally:
                    root.destroy()

    def test_synchronous_refusal_is_shown_as_an_error(self):
        root = self.make_root()
        try:
            window, launcher = self.make_godot_window(root, Future())
            with patch.object(
                launcher, "prepare_godot_async", side_effect=ValueError("標準版のみ")
            ):
                with patch("engine.project_workspace.messagebox.showerror") as error:
                    window._workspace._launch_godot()
            self.assertIn("標準版のみ", error.call_args.args[1])
            self.assertIsNone(window._workspace._godot_future)
        finally:
            root.destroy()

    def test_project_switch_cancels_a_preparation_that_has_not_started(self):
        root = self.make_root()
        try:
            future: Future[GodotInvocation] = Future()
            window, launcher = self.make_godot_window(root, future)
            window._workspace._launch_godot()
            window._set_project(replace(window.manifest, name="別プロジェクト"))
            self.assertTrue(future.cancelled())
            for _ in range(10):
                root.update()
                time.sleep(0.02)
            self.assertEqual(launcher.launched, [])
            self.assertIsNone(window._workspace._godot_future)
        finally:
            root.destroy()

    def test_project_switch_ignores_a_preparation_that_is_already_running(self):
        root = self.make_root()
        try:
            future: Future[GodotInvocation] = Future()
            future.set_running_or_notify_cancel()  # 実行中は取り消せない
            window, launcher = self.make_godot_window(root, future)
            window._workspace._launch_godot()
            window._set_project(replace(window.manifest, name="別プロジェクト"))
            future.set_result(self.invocation(window.manifest))
            for _ in range(10):
                root.update()
                time.sleep(0.02)
            self.assertEqual(launcher.launched, [], "古い選択の準備でゲームを起動してはいけない")
            self.assertIsNone(window._workspace._godot_future)
        finally:
            root.destroy()


class DiagnosisEditorManifestTests(TkSupport):
    """診断が、画面を開いた後に書き換えられた engine_project.json を読み直して対応を調べることを確かめる。"""

    ITEM = Diagnostic(ERROR, "event_tag_missing", "タグがありません", "events.json")

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.manifest_path = ProjectCreator().create_project(Path(self.temp.name), "診断")
        self.project_dir = self.manifest_path.parent
        (self.project_dir / "editor.py").write_text("", encoding="utf-8")
        (self.project_dir / "events.json").write_text("[]", encoding="utf-8")
        self.write_editors(["startup"])
        self.root = self.make_root()
        self.addCleanup(self.root.destroy)
        self.manifest = load_project_manifest(self.manifest_path)
        self.window = MainWindow(self.root, self.manifest, ProcessLauncher(self.manifest))

    def write_editors(self, ids):
        """engine_project.json のエディターを、指定したIDだけの定義に書き直す。"""
        raw = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        raw["content"] = {"events": "events.json"}
        raw["editors"] = [
            {"id": editor_id, "label": editor_id, "script": "editor.py", "edits": ["events"]}
            for editor_id in ids
        ]
        self.manifest_path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")

    def diagnose(self):
        """診断を1回行い、ダイアログへ渡された引数を返す（ダイアログ本体は開かない）。"""
        with (
            patch("engine.project_workspace.diagnose_project", return_value=[self.ITEM]),
            patch("engine.project_workspace.show_diagnostics") as show,
        ):
            self.window._workspace._diagnose_project()
        return show.call_args.kwargs

    def test_diagnosis_reads_the_editors_written_on_disk_after_startup(self):
        self.write_editors(["startup", "added"])
        kwargs = self.diagnose()
        # 読み直した定義を使う（起動後に増えた added も含む）
        self.assertEqual([e.id for e in kwargs["manifest"].editors], ["startup", "added"])
        # 起動時の定義で起動できる startup だけを押せる対象にする
        self.assertEqual(kwargs["launchable_ids"], frozenset({"startup"}))

    def test_a_broken_manifest_on_disk_falls_back_to_the_startup_manifest(self):
        self.manifest_path.write_text("{ 壊れた", encoding="utf-8")
        kwargs = self.diagnose()
        self.assertIs(kwargs["manifest"], self.window.manifest)
        self.assertEqual(kwargs["launchable_ids"], frozenset({"startup"}))


class CreateProjectFlowTests(TkSupport):
    """
    {
      責務: [
        CreateProjectFlowTests: 新規作成の順序（名前→作成先→確認画面）と、キャンセル時に何も作らないことを確かめる
      ]
    }
    """

    def run_create(self, template_result):
        # 名前・作成先・確認画面をモックし、呼び出し順と引数を記録する
        root = self.make_root()
        try:
            current = load_project_manifest(PROJECT_DIR / "engine_project.json")
            window = MainWindow(root, current, ProcessLauncher(current))
            temp = tempfile.TemporaryDirectory()
            self.addCleanup(temp.cleanup)
            calls = []

            def ask_name(*args, **kwargs):
                calls.append("name")
                return "my_game"

            def ask_folder(*args, **kwargs):
                calls.append("folder")
                return temp.name

            def confirm(*args, **kwargs):
                calls.append("confirm")
                self.confirm_kwargs = kwargs
                return template_result

            with ExitStack() as stack:
                stack.enter_context(
                    patch("engine.home_view.simpledialog.askstring", side_effect=ask_name)
                )
                stack.enter_context(
                    patch("engine.home_view.filedialog.askdirectory", side_effect=ask_folder)
                )
                stack.enter_context(patch("engine.home_view.choose_template", side_effect=confirm))
                stack.enter_context(patch("engine.home_view.messagebox.showinfo"))
                error = stack.enter_context(patch("engine.home_view.messagebox.showerror"))
                window.show_home()
                window._home._create_project()
            return calls, Path(temp.name), error
        finally:
            root.destroy()

    def test_name_then_folder_then_confirmation_and_creates_after_confirm(self):
        calls, folder, error = self.run_create("minimal")
        self.assertEqual(calls, ["name", "folder", "confirm"])
        self.assertEqual(self.confirm_kwargs["project_name"], "my_game")
        self.assertEqual(self.confirm_kwargs["destination"], folder)
        self.assertTrue((folder / "my_game" / "engine_project.json").is_file())
        error.assert_not_called()

    def test_cancel_at_confirmation_creates_nothing(self):
        calls, folder, error = self.run_create(None)
        self.assertEqual(calls, ["name", "folder", "confirm"])
        self.assertEqual(list(folder.iterdir()), [])
        error.assert_not_called()


if __name__ == "__main__":
    unittest.main()
