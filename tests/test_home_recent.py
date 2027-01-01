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

from engine import scroll_frame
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
        self.assertTrue(any(text.startswith("見つかりません。") for text in self.labels()))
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


if __name__ == "__main__":
    import unittest

    unittest.main()
