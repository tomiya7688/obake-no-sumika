"""利用者設定（保存先・最近のプロジェクト・壊れた時の扱い）と、Godot の解決順を確かめる。"""

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

PROJECT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_DIR))

from engine import godot_runner, user_settings
from engine.file_lock import exclusive_lock
from engine.user_settings import MAX_RECENT_PROJECTS, SettingsStore, UserSettings
from tests.user_settings_support import SETTINGS_ENV

# 別プロセスから update を1回呼ぶ子プロセスの中身（引数: プロジェクトのパス）
UPDATE_CHILD = """
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from engine.user_settings import SettingsStore, UserSettings
project = Path(sys.argv[2])
SettingsStore().update(lambda s: s.remember_project(project), UserSettings())
"""

# ロックを取ったまま待つ子プロセスの中身（引数: プロジェクトフォルダーの設定ファイル）
HOLD_CHILD = """
import sys, time
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from engine.file_lock import exclusive_lock
with exclusive_lock(Path(sys.argv[2])):
    print("locked", flush=True)
    time.sleep(60)
"""


# {
#   "責務": "一時フォルダーに利用者設定のファイルを用意する（実際の利用者設定は読まない）",
#   "フィールド": ["folder: 一時フォルダー", "path: settings.json のパス", "store: そのパスを指す SettingsStore"]
# }
class SettingsTestCase(unittest.TestCase):
    """一時フォルダーの中に利用者設定を作る（実際の利用者設定は読まない）。"""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.path = self.folder / "settings.json"
        self.store = SettingsStore(self.path)


# {
#   "責務": "保存先の決め方（環境変数・Windows・その他の OS・ホームが無い時）を確かめる",
#   "フィールド": []
# }
class DefaultPathTests(SettingsTestCase):
    def test_the_environment_variable_overrides_the_location(self):
        with patch.dict(os.environ, {SETTINGS_ENV: str(self.path)}):
            self.assertEqual(user_settings.default_settings_path(), self.path.resolve())

    def test_windows_uses_local_app_data(self):
        env = {"LOCALAPPDATA": str(self.folder)}
        with (
            patch.dict(os.environ, env, clear=False),
            patch.object(user_settings.sys, "platform", "win32"),
        ):
            os.environ.pop(SETTINGS_ENV, None)
            path = user_settings.default_settings_path()
        self.assertEqual(path, (self.folder / "obake-engine" / "settings.json").resolve())

    def test_other_platforms_use_the_xdg_config_home(self):
        env = {"XDG_CONFIG_HOME": str(self.folder)}
        with (
            patch.dict(os.environ, env, clear=False),
            patch.object(user_settings.sys, "platform", "linux"),
        ):
            os.environ.pop(SETTINGS_ENV, None)
            path = user_settings.default_settings_path()
        self.assertEqual(path, (self.folder / "obake-engine" / "settings.json").resolve())

    def test_no_home_folder_is_reported_as_an_os_error_not_a_crash(self):
        with patch.object(user_settings.Path, "home", side_effect=RuntimeError("no home")):
            with (
                patch.dict(os.environ, {}, clear=True),
                patch.object(user_settings.sys, "platform", "linux"),
            ):
                settings, problem = SettingsStore().load()
                with self.assertRaises(OSError):
                    SettingsStore().save(UserSettings())
        self.assertEqual(settings, UserSettings())
        self.assertIn("ホームフォルダー", problem or "")


# {
#   "責務": "最近のプロジェクトの順序・重複・上限・外す操作を確かめる",
#   "フィールド": []
# }
class RecentListTests(SettingsTestCase):
    def test_the_opened_project_goes_first_and_repeats_are_merged(self):
        first = self.folder / "a" / "engine_project.json"
        second = self.folder / "b" / "engine_project.json"
        settings = UserSettings().remember_project(first).remember_project(second)
        settings = settings.remember_project(first)
        self.assertEqual(settings.recent_projects, (str(first), str(second)))

    def test_at_most_five_projects_are_kept(self):
        settings = UserSettings()
        for index in range(MAX_RECENT_PROJECTS + 2):
            settings = settings.remember_project(self.folder / str(index) / "engine_project.json")
        self.assertEqual(len(settings.recent_projects), MAX_RECENT_PROJECTS)
        self.assertEqual(
            settings.recent_projects[0], str(self.folder / "6" / "engine_project.json")
        )

    @unittest.skipUnless(sys.platform == "win32", "Windows paths are case-insensitive")
    def test_windows_paths_differing_only_in_case_are_one_entry(self):
        lower = str(self.folder / "game" / "engine_project.json")
        settings = UserSettings(recent_projects=(lower,))
        settings = settings.remember_project(Path(lower.upper()))
        self.assertEqual(len(settings.recent_projects), 1)

    def test_forgetting_removes_only_the_list_entry(self):
        project = self.folder / "game" / "engine_project.json"
        project.parent.mkdir()
        project.write_text("{}", encoding="utf-8")
        settings = UserSettings().remember_project(project).forget_project(str(project))
        self.assertEqual(settings.recent_projects, ())
        self.assertTrue(project.exists())


# {
#   "責務": "設定の読込・保存、壊れたファイルの扱い、保存の失敗を確かめる",
#   "フィールド": []
# }
class StoreTests(SettingsTestCase):
    def test_a_missing_file_gives_the_defaults_without_a_problem(self):
        self.assertEqual(self.store.load(), (UserSettings(), None))

    def test_saved_values_are_read_back(self):
        project = self.folder / "game" / "engine_project.json"
        settings = UserSettings().remember_project(project).with_godot_path(str(project))
        self.store.save(settings)
        loaded, problem = self.store.load()
        self.assertIsNone(problem)
        self.assertEqual(loaded, settings)
        data = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(data["schema_version"], 1)

    def test_a_syntax_error_is_reported_with_its_position(self):
        self.path.write_text("{", encoding="utf-8")
        settings, problem = self.store.load()
        self.assertEqual(settings, UserSettings())
        self.assertEqual(problem, "JSONの書式が正しくありません（1行目の2文字目）")

    def test_a_wrong_type_is_reported_and_the_defaults_are_used(self):
        self.path.write_text(
            json.dumps({"schema_version": 1, "recent_projects": "x", "godot_path": None}),
            encoding="utf-8",
        )
        settings, problem = self.store.load()
        self.assertEqual(settings, UserSettings())
        self.assertIn("recent_projects", problem or "")

    def test_saving_over_a_broken_file_keeps_it_aside_first(self):
        self.path.write_text("{", encoding="utf-8")
        self.store.save(UserSettings(recent_projects=("x",)))
        self.assertEqual(
            self.path.with_name("settings.json.broken").read_text(encoding="utf-8"), "{"
        )
        self.assertEqual(self.store.load()[0].recent_projects, ("x",))

    def test_a_second_broken_file_does_not_overwrite_the_first_backup(self):
        backup = self.path.with_name("settings.json.broken")
        backup.write_text("old", encoding="utf-8")
        self.path.write_text("{", encoding="utf-8")
        self.store.save(UserSettings())
        self.assertEqual(backup.read_text(encoding="utf-8"), "old")
        self.assertEqual(
            self.path.with_name("settings.json.broken2").read_text(encoding="utf-8"), "{"
        )

    def test_a_save_that_cannot_be_written_raises_an_os_error(self):
        blocker = self.folder / "blocked"
        blocker.write_text("file", encoding="utf-8")
        with self.assertRaises(OSError):
            SettingsStore(blocker / "settings.json").save(UserSettings())


# {
#   "責務": "UTF-8 として読めない設定ファイルを、壊れた設定として扱い退避することを確かめる",
#   "フィールド": []
# }
class UndecodableTests(SettingsTestCase):
    def test_bytes_that_are_not_utf8_are_reported_and_kept_aside_on_save(self):
        self.path.write_bytes(b"\x83\x41{")
        settings, problem = self.store.load()
        self.assertEqual(settings, UserSettings())
        self.assertIn("UTF-8", problem or "")
        moved = self.store.save(UserSettings(recent_projects=("x",)))
        self.assertEqual(moved, self.path.with_name("settings.json.broken"))
        self.assertIsNotNone(moved)
        self.assertEqual((moved or self.path).read_bytes(), b"\x83\x41{")
        self.assertEqual(self.store.load()[0].recent_projects, ("x",))

    def test_a_normal_save_reports_no_moved_file(self):
        self.assertIsNone(self.store.save(UserSettings()))


# {
#   "責務": "Godot の優先順（引数・環境変数・利用者設定・自動検出）と、消えた設定で落ちないことを確かめる",
#   "フィールド": []
# }
class GodotChoiceTests(SettingsTestCase):
    def setUp(self):
        super().setUp()
        self.executable = self.folder / "godot.exe"
        self.executable.write_text("", encoding="utf-8")
        self.other = self.folder / "other.exe"
        self.other.write_text("", encoding="utf-8")

    def settings_file(self, godot_path):
        self.store.save(UserSettings(godot_path=str(godot_path)))

    def test_the_argument_beats_the_environment_and_the_saved_choice(self):
        self.settings_file(self.other)
        with patch.dict(os.environ, {"GODOT_BIN": str(self.other), SETTINGS_ENV: str(self.path)}):
            source, path = godot_runner.choose_godot(self.executable)
        self.assertEqual((source, path), ("引数", self.executable.resolve()))

    def test_the_environment_beats_the_saved_choice(self):
        self.settings_file(self.other)
        with patch.dict(
            os.environ, {"GODOT_BIN": str(self.executable), SETTINGS_ENV: str(self.path)}
        ):
            source, path = godot_runner.choose_godot()
        self.assertEqual((source, path), ("環境変数 GODOT_BIN", self.executable.resolve()))

    def test_the_saved_choice_is_used_when_nothing_else_is_set(self):
        self.settings_file(self.executable)
        with patch.dict(os.environ, {SETTINGS_ENV: str(self.path)}):
            os.environ.pop("GODOT_BIN", None)
            source, path = godot_runner.choose_godot()
        self.assertEqual((source, path), ("利用者設定", self.executable.resolve()))

    def test_a_saved_choice_that_is_missing_never_falls_back_to_the_path(self):
        self.settings_file(self.folder / "gone.exe")
        with (
            patch.dict(os.environ, {SETTINGS_ENV: str(self.path)}),
            patch.object(godot_runner.shutil, "which", return_value=str(self.other)),
        ):
            os.environ.pop("GODOT_BIN", None)
            with self.assertRaises(FileNotFoundError):
                godot_runner.choose_godot()

    def test_callers_that_must_not_read_the_settings_ignore_them(self):
        self.settings_file(self.folder / "gone.exe")
        with (
            patch.dict(os.environ, {SETTINGS_ENV: str(self.path)}),
            patch.object(godot_runner.shutil, "which", return_value=str(self.other)),
        ):
            os.environ.pop("GODOT_BIN", None)
            path = godot_runner.resolve_godot(use_user_settings=False)
        self.assertEqual(path, Path(str(self.other)).resolve())


# {
#   "責務": "複数のエンジンが同じ設定を更新した時に、互いの変更を消さず、ロックで待ち・解放することを確かめる",
#   "フィールド": []
# }
class SharedUpdateTests(SettingsTestCase):
    """古い値を持つ Store が更新しても、他方の変更が残ることを一時フォルダーで確かめる。"""

    def test_both_recent_lists_survive_stale_stores(self):
        first = self.folder / "a" / "engine_project.json"
        second = self.folder / "b" / "engine_project.json"
        stale = UserSettings()
        SettingsStore(self.path).update(lambda s: s.remember_project(first), stale)
        SettingsStore(self.path).update(lambda s: s.remember_project(second), stale)
        loaded, problem = self.store.load()
        self.assertIsNone(problem)
        self.assertEqual(loaded.recent_projects, (str(second), str(first)))

    def test_a_godot_change_and_a_project_change_are_both_kept(self):
        project = self.folder / "game" / "engine_project.json"
        godot = self.folder / "godot.exe"
        stale = UserSettings()
        SettingsStore(self.path).update(lambda s: s.with_godot_path(str(godot)), stale)
        SettingsStore(self.path).update(lambda s: s.remember_project(project), stale)
        loaded = self.store.load()[0]
        self.assertEqual(loaded.godot_path, str(godot))
        self.assertEqual(loaded.recent_projects, (str(project),))

    def test_an_item_removed_by_one_store_does_not_come_back_from_a_stale_store(self):
        first = self.folder / "a" / "engine_project.json"
        second = self.folder / "b" / "engine_project.json"
        third = self.folder / "c" / "engine_project.json"
        self.store.save(UserSettings(recent_projects=(str(first), str(second))))
        stale = self.store.load()[0]
        SettingsStore(self.path).update(lambda s: s.forget_project(str(first)), stale)
        SettingsStore(self.path).update(lambda s: s.remember_project(third), stale)
        self.assertEqual(self.store.load()[0].recent_projects, (str(third), str(second)))

    def test_the_later_godot_choice_wins(self):
        first = self.folder / "first.exe"
        second = self.folder / "second.exe"
        stale = UserSettings()
        SettingsStore(self.path).update(lambda s: s.with_godot_path(str(first)), stale)
        SettingsStore(self.path).update(lambda s: s.with_godot_path(str(second)), stale)
        self.assertEqual(self.store.load()[0].godot_path, str(second))

    def test_a_missing_file_uses_the_current_settings_as_the_base(self):
        current = UserSettings(recent_projects=("kept",))
        settings, moved = self.store.update(lambda s: s.with_godot_path("g.exe"), current)
        self.assertIsNone(moved)
        self.assertEqual(settings, UserSettings(("kept",), "g.exe"))
        self.assertEqual(self.store.load()[0], settings)

    def test_a_broken_file_is_moved_aside_and_the_current_settings_are_the_base(self):
        self.path.write_text("{", encoding="utf-8")
        current = UserSettings(recent_projects=("kept",))
        settings, moved = self.store.update(lambda s: s.with_godot_path("g.exe"), current)
        self.assertEqual(moved, self.path.with_name("settings.json.broken"))
        self.assertEqual(settings, UserSettings(("kept",), "g.exe"))

    def test_a_file_that_is_not_utf8_is_moved_aside_by_an_update(self):
        self.path.write_bytes(b"\x83\x41{")
        settings, moved = self.store.update(
            lambda s: s.remember_project(self.folder / "x.json"), UserSettings()
        )
        self.assertEqual(moved, self.path.with_name("settings.json.broken"))
        self.assertEqual(self.store.load()[0], settings)

    def test_a_file_that_cannot_be_read_is_not_overwritten(self):
        self.store.save(UserSettings(recent_projects=("keep",)))
        before = self.path.read_bytes()
        calls = []
        original = Path.read_text

        def deny(target, *args, **kwargs):
            if target == self.path:
                raise PermissionError("denied")
            return original(target, *args, **kwargs)

        def change(settings):
            calls.append(settings)
            return settings.forget_project("keep")

        with patch.object(Path, "read_text", deny):
            with self.assertRaises(OSError):
                self.store.update(change, UserSettings())
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(calls, [])

    def test_the_latest_reader_gives_none_for_missing_or_broken_files(self):
        self.assertIsNone(self.store.latest())
        self.path.write_text("{", encoding="utf-8")
        self.assertIsNone(self.store.latest())
        self.path.write_bytes(b"\x83\x41{")
        self.assertIsNone(self.store.latest())
        self.assertEqual(self.path.read_bytes(), b"\x83\x41{")

    def test_the_latest_reader_returns_the_saved_values(self):
        self.store.save(UserSettings(recent_projects=("x",)))
        self.assertEqual(self.store.latest(), UserSettings(recent_projects=("x",)))

    def test_four_processes_each_add_a_project_and_all_survive(self):
        projects = [self.folder / str(index) / "engine_project.json" for index in range(4)]
        env = {**os.environ, SETTINGS_ENV: str(self.path)}
        children = [
            subprocess.Popen(
                [sys.executable, "-c", UPDATE_CHILD, str(PROJECT_DIR), str(project)],
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            for project in projects
        ]
        for child in children:
            _, err = child.communicate(timeout=60)
            self.assertEqual(child.returncode, 0, err.decode(errors="replace"))
        loaded, problem = self.store.load()
        self.assertIsNone(problem)
        self.assertEqual(
            sorted(loaded.recent_projects), sorted(str(project) for project in projects)
        )


# {
#   "責務": "プロセス間の排他ロックが、待ち・時間切れ・解放・プロセスの強制終了で正しく働くことを確かめる",
#   "フィールド": []
# }
class FileLockTests(SettingsTestCase):
    """ロックは settings.json の隣の .lock で行い、ロックファイルは消さないことを確かめる。"""

    def test_the_lock_file_is_next_to_the_settings_and_is_kept(self):
        self.store.save(UserSettings())
        self.assertTrue(self.path.with_name("settings.json.lock").exists())

    def test_a_held_lock_makes_a_second_attempt_fail_in_time(self):
        with exclusive_lock(self.path, timeout=0.2):
            start = time.monotonic()
            with self.assertRaises(OSError) as raised:
                with exclusive_lock(self.path, timeout=0.2):
                    pass
            elapsed = time.monotonic() - start
        self.assertIn("ほかのエンジンが設定を保存中です", str(raised.exception))
        self.assertLess(elapsed, 2.0)

    def test_an_update_during_a_held_lock_fails_and_leaves_the_file_alone(self):
        self.store.save(UserSettings(recent_projects=("x",)))
        before = self.path.read_bytes()
        with exclusive_lock(self.path, timeout=5.0):
            with self.assertRaises(OSError):
                self.store.update(lambda s: s.forget_project("x"), UserSettings())
        self.assertEqual(self.path.read_bytes(), before)

    def test_the_lock_can_be_taken_again_after_release(self):
        with exclusive_lock(self.path):
            pass
        with exclusive_lock(self.path, timeout=0.2):
            pass

    def test_a_killed_lock_holder_releases_the_lock(self):
        env = {**os.environ, SETTINGS_ENV: str(self.path)}
        holder = subprocess.Popen(
            [sys.executable, "-c", HOLD_CHILD, str(PROJECT_DIR), str(self.path)],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        stdout, stderr = holder.stdout, holder.stderr
        assert stdout is not None and stderr is not None
        try:
            self.assertEqual(stdout.readline().decode().strip(), "locked")
            with self.assertRaises(OSError):
                with exclusive_lock(self.path, timeout=0.2):
                    pass
            holder.kill()
            holder.wait(timeout=30)
            with exclusive_lock(self.path, timeout=2.0):
                pass
        finally:
            if holder.poll() is None:
                holder.kill()
                holder.wait(timeout=30)
            stdout.close()
            stderr.close()


if __name__ == "__main__":
    unittest.main()
