"""ホームの最近のプロジェクト・Godotの場所・設定の保存失敗・ホイールの束ね直しを確かめる。"""

import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

PROJECT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_DIR))

from tests.tk_support import require_tk

require_tk()

import tkinter as tk

from engine import godot_runner, scroll_frame
from engine.main_window import MainWindow
from engine.manifest_loader import load_project_manifest
from engine.user_settings import SettingsStore, UserSettings
from tests.test_home_view import BUNDLED, HomeSupport, texts, widgets
from tests.user_settings_support import SETTINGS_ENV


# {
#   "責務": "ホームの最近のプロジェクト・Godotの場所・保存の失敗・ホイールの束ね直しを、一時フォルダーの設定で確かめる",
#   "フィールド": []
# }
class RecentAndGodotTests(HomeSupport):
    """利用者設定の画面上の扱いを、一時フォルダーの設定ファイルで確かめる。"""

    def setUp(self):
        super().setUp()
        self.store = SettingsStore(self.temp / "settings.json")
        godot_env = patch.dict(os.environ, {}, clear=False)
        godot_env.start()
        self.addCleanup(godot_env.stop)
        os.environ.pop("GODOT_BIN", None)

    def labels(self):
        return [label.cget("text") for label in widgets(self.root, "TLabel")]

    def test_an_opened_project_is_listed_first_and_opens_from_its_name(self):
        window = MainWindow(self.root)
        self.assertTrue(window.try_open(BUNDLED))
        window.show_home()
        name = load_project_manifest(BUNDLED).name
        self.assertIn(name, texts(self.root))
        self.assertEqual(self.store.load()[0].recent_projects, (str(BUNDLED.resolve()),))

    def test_a_missing_entry_is_marked_and_removing_it_keeps_the_file(self):
        project = self.temp / "kept" / "engine_project.json"
        project.parent.mkdir()
        project.write_text("{}", encoding="utf-8")
        missing = self.temp / "gone" / "engine_project.json"
        self.store.save(UserSettings(recent_projects=(str(missing), str(project))))
        window = MainWindow(self.root)
        self.assertIn(str(missing), self.labels())
        window.forget_recent(str(missing))
        self.assertEqual(self.store.load()[0].recent_projects, (str(project),))
        self.assertNotIn(str(missing), self.labels())
        self.assertTrue(project.exists())

    def test_an_empty_list_shows_the_bundled_project_as_the_first_entry(self):
        MainWindow(self.root)
        self.assertIn("最近開いた項目がないため、同梱のプロジェクトを表示しています", self.labels())
        self.assertIn(load_project_manifest(BUNDLED).name, texts(self.root))

    def test_a_missing_godot_choice_is_shown_and_can_be_reset(self):
        self.store.save(UserSettings(godot_path=str(self.temp / "gone.exe")))
        window = MainWindow(self.root)
        self.assertTrue(
            any(text.startswith("利用者設定の Godot が見つかりません") for text in self.labels())
        )
        window.reset_godot_path()
        self.assertIsNone(self.store.load()[0].godot_path)

    def test_the_environment_variable_is_said_to_win_over_the_choice(self):
        with patch.dict(os.environ, {"GODOT_BIN": str(BUNDLED)}):
            MainWindow(self.root)
        self.assertIn(
            "GODOT_BIN が設定されているため、ここで指定した場所は使われません。", self.labels()
        )

    def test_a_broken_settings_file_is_reported_and_moved_aside_on_the_next_save(self):
        self.store.path.write_text("{", encoding="utf-8")
        window = MainWindow(self.root)
        self.assertIn("既定値で動きます", window.status.get())
        self.assertTrue(window.try_open(BUNDLED))
        self.assertEqual(
            self.store.path.with_name("settings.json.broken").read_text(encoding="utf-8"), "{"
        )
        self.assertEqual(
            json.loads(self.store.path.read_text(encoding="utf-8"))["schema_version"], 1
        )

    def test_a_save_failure_is_reported_and_the_project_still_opens(self):
        blocker = self.temp / "blocked"
        blocker.write_text("file", encoding="utf-8")
        with patch.dict(os.environ, {SETTINGS_ENV: str(blocker / "settings.json")}):
            window = MainWindow(self.root)
            self.assertTrue(window.try_open(BUNDLED))
        self.assertIn("設定を保存できませんでした", window.status.get())
        self.assertIsNotNone(window.manifest)

    def test_redrawing_the_home_does_not_stack_wheel_bindings(self):
        window = MainWindow(self.root)
        before = self.root.bind("<MouseWheel>")
        for _ in range(3):
            window.show_home()
        self.assertEqual(self.root.bind("<MouseWheel>"), before)
        self.assertEqual(len(scroll_frame._WHEEL_FRAMES[self.root]), 1)


# {
#   "責務": "読めない設定ファイル・読めない定義の一覧項目・Godot の日本語の文・起動時の知らせを、画面の操作で確かめる",
#   "フィールド": []
# }
class RepairTests(HomeSupport):
    """Regression checks for the reported home-screen problems."""

    def setUp(self):
        super().setUp()
        self.store = SettingsStore(self.temp / "settings.json")
        env = patch.dict(os.environ, {}, clear=False)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("GODOT_BIN", None)

    def labels(self):
        return [label.cget("text") for label in widgets(self.root, "TLabel")]

    def test_an_undecodable_settings_file_does_not_stop_the_startup(self):
        self.store.path.write_bytes(b"\x83\x41{")
        window = MainWindow(self.root)
        self.assertIn("既定値で動きます", window.status.get())
        self.assertIsNone(window.failure)

    def test_opening_a_project_keeps_the_broken_file_and_reports_its_name_once(self):
        self.store.path.write_bytes(b"\x83\x41{")
        window = MainWindow(self.root)
        self.assertTrue(window.try_open(BUNDLED))
        status = window.status.get()
        self.assertIsNotNone(window.manifest)
        self.assertIn("既定値で動きます", status)
        self.assertIn("settings.json.broken", status)
        self.assertEqual(
            self.store.path.with_name("settings.json.broken").read_bytes(), b"\x83\x41{"
        )
        window.open_project(BUNDLED)
        self.assertNotIn("既定値で動きます", window.status.get())

    def test_a_broken_settings_notice_is_shown_once_when_a_project_starts_the_window(self):
        from engine.process_launcher import ProcessLauncher

        self.store.path.write_bytes(b"\x83\x41{")
        manifest = load_project_manifest(BUNDLED)
        window = MainWindow(self.root, manifest, ProcessLauncher(manifest))
        status = window.status.get()
        self.assertEqual(status.count("既定値で動きます"), 1)
        self.assertEqual(status.count("退避しました"), 1)
        self.assertIn("settings.json.broken", status)
        self.assertTrue(status.startswith("準備できました。"))

    def test_an_unreadable_definition_stays_a_button_that_shows_the_failure(self):
        folder = self.temp / "broken-game"
        folder.mkdir()
        project = folder / "engine_project.json"
        project.write_text("{", encoding="utf-8")
        self.store.save(UserSettings(recent_projects=(str(project),)))
        window = MainWindow(self.root)
        self.assertIn("（読み込めません）broken-game", texts(self.root))
        self.assertNotIn("見つかりません", self.labels())
        self.assertFalse(window.try_open(project))
        self.assertIsNotNone(window.failure)
        self.assertIn("プロジェクトの定義を読み込めませんでした", self.labels())

    def test_missing_automatic_godot_is_explained_in_japanese(self):
        with patch.object(godot_runner.shutil, "which", return_value=None):
            MainWindow(self.root)
        texts_shown = self.labels()
        self.assertIn(
            "見つかりません。「変更」から Godot 4 の実行ファイルを選んでください", texts_shown
        )
        self.assertFalse(any("not found" in text for text in texts_shown))

    def test_a_missing_godot_bin_file_is_named_in_japanese(self):
        missing = self.temp / "nope.exe"
        with patch.dict(os.environ, {"GODOT_BIN": str(missing)}):
            MainWindow(self.root)
        self.assertIn(
            f"環境変数 GODOT_BIN が指すファイルがありません: {missing.resolve()}", self.labels()
        )


# {
#   "責務": "二つのエンジンの画面が同じ利用者設定を使う時に、互いの最近のプロジェクトを消さず、保存の失敗後も一覧を保つことを確かめる",
#   "フィールド": []
# }
class TwoEnginesTests(HomeSupport):
    """同じ設定ファイルを指す二つの画面を、一時フォルダーの設定で確かめる。"""

    def setUp(self):
        super().setUp()
        self.store = SettingsStore(self.temp / "settings.json")
        env = patch.dict(os.environ, {}, clear=False)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("GODOT_BIN", None)
        self.other_root = tk.Tk()
        self.other_root.withdraw()
        self.addCleanup(self.other_root.destroy)

    def labels(self):
        return [label.cget("text") for label in widgets(self.root, "TLabel")]

    def other_project(self):
        """読める別のプロジェクトの定義を一時フォルダーに作る。"""
        folder = self.temp / "other-game"
        folder.mkdir()
        (folder / "game.py").write_text("", encoding="utf-8")
        manifest = folder / "engine_project.json"
        manifest.write_text(
            json.dumps({"schema_version": 1, "name": "別のゲーム", "entrypoint": "game.py"}),
            encoding="utf-8",
        )
        return manifest

    def test_a_project_opened_in_one_window_is_listed_on_the_other_home(self):
        other = self.other_project()
        first = MainWindow(self.root)
        second = MainWindow(self.other_root)
        self.assertTrue(first.try_open(other))
        second.show_home()
        self.assertIn("別のゲーム", texts(self.other_root))
        self.assertIn(str(other.resolve()), second.settings.recent_projects)

    def test_the_other_windows_change_is_not_lost_when_this_window_saves(self):
        other = self.other_project()
        first = MainWindow(self.root)
        second = MainWindow(self.other_root)
        self.assertTrue(first.try_open(other))
        second.reset_godot_path()
        self.assertEqual(self.store.load()[0].recent_projects, (str(other.resolve()),))

    def test_the_home_keeps_memory_when_the_file_is_broken_and_adds_no_notice(self):
        window = MainWindow(self.root)
        self.assertTrue(window.try_open(BUNDLED))
        self.store.path.write_text("{", encoding="utf-8")
        window.show_home()
        self.assertIn(load_project_manifest(BUNDLED).name, texts(self.root))
        self.assertNotIn("既定値で動きます", window.status.get())

    def test_the_list_in_memory_survives_a_failed_save(self):
        window = MainWindow(self.root)
        self.assertTrue(window.try_open(BUNDLED))
        blocker = self.temp / "blocked"
        blocker.write_text("file", encoding="utf-8")
        with patch.dict(os.environ, {SETTINGS_ENV: str(blocker / "settings.json")}):
            window.reset_godot_path()
            self.assertIn("設定を保存できませんでした", window.status.get())
            window.show_home()
            self.assertIn(load_project_manifest(BUNDLED).name, texts(self.root))

    def test_a_change_that_failed_to_save_is_written_with_the_next_save(self):
        other = self.other_project()
        window = MainWindow(self.root)
        blocker = self.temp / "blocked"
        blocker.write_text("file", encoding="utf-8")
        with patch.dict(os.environ, {SETTINGS_ENV: str(blocker / "settings.json")}):
            self.assertTrue(window.try_open(other))
        self.assertFalse(self.store.path.exists())
        self.assertTrue(window.try_open(BUNDLED))
        self.assertEqual(
            self.store.load()[0].recent_projects,
            (str(BUNDLED.resolve()), str(other.resolve())),
        )

    def test_failed_changes_are_applied_once_to_the_saved_list_when_the_file_was_missing(self):
        saved_five = tuple(str(self.temp / f"x{i}" / "engine_project.json") for i in range(1, 6))
        added = self.temp / "a" / "engine_project.json"
        later = self.temp / "b" / "engine_project.json"
        self.store.update(lambda _: UserSettings(recent_projects=saved_five), UserSettings())
        window = MainWindow(self.root)
        self.store.path.unlink()
        with patch.object(SettingsStore, "update", side_effect=OSError("blocked")):
            window._remember(added)
            window.forget_recent(str(added))
            window._remember(later)
            failing = window.settings.recent_projects
        window.reset_godot_path()
        expected = (str(later), *saved_five[:4])
        self.assertEqual(self.store.load()[0].recent_projects, expected)
        self.assertEqual(failing, expected)


if __name__ == "__main__":
    import unittest

    unittest.main()
