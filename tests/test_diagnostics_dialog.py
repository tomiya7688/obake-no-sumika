import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

PROJECT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_DIR))

from tests.tk_support import require_tk

require_tk()

import tkinter as tk

from engine import ui_theme
from engine.diagnostics_dialog import OPEN_EDITOR_LABEL, show_diagnostics, summary_text
from engine.main_window import MainWindow
from engine.manifest_loader import load_project_manifest
from engine.process_launcher import ProcessLauncher
from engine.project_creator import ProjectCreator
from engine.project_diagnostics import ERROR, WARNING, Diagnostic


def find(widget: tk.Misc, kind: str) -> list:
    found = [widget] if widget.winfo_class() == kind else []
    for child in widget.winfo_children():
        found.extend(find(child, kind))
    return found


class DiagnosticsDialogTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk を開けません: {error}")
        self.root.withdraw()
        ui_theme.apply(self.root)

    def tearDown(self):
        self.root.destroy()

    def open_dialog(self, diagnostics):
        """ダイアログを開き、表示内容を読み取ってから閉じる。"""
        seen = {}

        def inspect():
            window = next(w for w in self.root.winfo_children() if isinstance(w, tk.Toplevel))
            labels = [w.cget("text") for w in find(window, "TLabel")]
            tables = find(window, "Treeview")
            seen["labels"] = labels
            seen["rows"] = (
                [tables[0].item(row, "values") for row in tables[0].get_children()]
                if tables
                else []
            )
            next(b for b in find(window, "TButton") if b.cget("text") == "閉じる").invoke()

        self.root.after(50, inspect)
        show_diagnostics(self.root, "テスト", diagnostics)
        return seen

    def test_no_problems_says_so_and_shows_no_table(self):
        seen = self.open_dialog([])
        self.assertIn("問題は見つかりませんでした", seen["labels"])
        self.assertEqual(seen["rows"], [])

    def test_each_diagnostic_is_a_row_with_japanese_severity_and_file(self):
        items = [
            Diagnostic(ERROR, "event_tag_missing", "タグがありません", "events.json"),
            Diagnostic(
                WARNING, "conversation_dropped", "会話1が捨てられます", "conversations.json"
            ),
        ]
        seen = self.open_dialog(items)
        self.assertEqual(
            seen["rows"],
            [
                ("エラー", "event_tag_missing", "タグがありません", "events.json"),
                ("警告", "conversation_dropped", "会話1が捨てられます", "conversations.json"),
            ],
        )
        self.assertIn("エラー 1 件 / 警告 1 件 / 情報 0 件", seen["labels"])

    def test_summary_text_counts_each_severity(self):
        self.assertEqual(summary_text([]), "問題は見つかりませんでした")
        self.assertEqual(
            summary_text([Diagnostic(WARNING, "a", "b"), Diagnostic(WARNING, "c", "d")]),
            "エラー 0 件 / 警告 2 件 / 情報 0 件",
        )


class MainWindowDiagnoseTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk を開けません: {error}")
        self.root.withdraw()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        manifest_path = ProjectCreator().create_project(Path(self.temp.name), "診断", "observation")
        manifest = load_project_manifest(manifest_path)
        self.window = MainWindow(self.root, manifest, ProcessLauncher(manifest))
        self.manifest_path = manifest_path

    def tearDown(self):
        self.root.destroy()

    def test_the_main_window_has_a_validate_button_wired_to_the_diagnosis(self):
        labels = [b.cget("text") for b in find(self.root, "TButton")]
        self.assertIn("プロジェクトを検証", labels)
        with patch("engine.project_workspace.show_diagnostics") as shown:
            self.window._workspace._diagnose_project()
        shown.assert_called_once()
        self.assertEqual(shown.call_args.args[2], [])
        self.assertEqual(self.window.status.get(), "診断: 問題は見つかりませんでした")

    def test_errors_are_shown_and_the_status_asks_to_fix_before_launch(self):
        (self.manifest_path.parent / "events.json").write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "events": [{"id": "r", "label": "R", "required_tag": "umbrella"}],
                }
            ),
            encoding="utf-8",
        )
        with patch("engine.project_workspace.show_diagnostics") as shown:
            self.window._workspace._diagnose_project()
        self.assertEqual([d.code for d in shown.call_args.args[2]], ["event_tag_missing"])
        self.assertIn("起動前に直してください", self.window.status.get())


if __name__ == "__main__":
    unittest.main()


class RealButtonDiagnosisTests(unittest.TestCase):
    """差し替えなしで、画面のボタン → 診断 → 実際のダイアログの表示まで通す。"""

    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk を開けません: {error}")
        self.root.withdraw()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

    def tearDown(self):
        self.root.destroy()

    def click_and_read(self, manifest_path: Path):
        manifest = load_project_manifest(manifest_path)
        window = MainWindow(self.root, manifest, ProcessLauncher(manifest))
        seen = {}

        def inspect():
            dialog = next(w for w in self.root.winfo_children() if isinstance(w, tk.Toplevel))
            tables = find(dialog, "Treeview")
            seen["rows"] = (
                [tables[0].item(r, "values") for r in tables[0].get_children()] if tables else []
            )
            seen["labels"] = [w.cget("text") for w in find(dialog, "TLabel")]
            next(b for b in find(dialog, "TButton") if b.cget("text") == "閉じる").invoke()

        self.root.after(80, inspect)
        button = next(
            b for b in find(self.root, "TButton") if b.cget("text") == "プロジェクトを検証"
        )
        button.invoke()
        return window, seen

    def test_the_real_project_shows_no_problems_in_the_real_dialog(self):
        window, seen = self.click_and_read(PROJECT_DIR / "engine_project.json")
        self.assertEqual(seen["rows"], [])
        self.assertIn("問題は見つかりませんでした", seen["labels"])
        self.assertEqual(window.status.get(), "診断: 問題は見つかりませんでした")

    def test_a_broken_project_shows_its_problems_in_the_real_dialog(self):
        manifest = ProjectCreator().create_project(Path(self.temp.name), "壊れた", "observation")
        (manifest.parent / "events.json").write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "events": [{"id": "r", "label": "R", "required_tag": "umbrella"}],
                }
            ),
            encoding="utf-8",
        )
        (manifest.parent / "conversations.json").write_text(
            json.dumps([{"steps": [{"type": "dance"}]}]), encoding="utf-8"
        )
        window, seen = self.click_and_read(manifest)
        self.assertEqual(
            [row[1] for row in seen["rows"]], ["event_tag_missing", "conversation_dropped"]
        )
        self.assertEqual([row[0] for row in seen["rows"]], ["エラー", "警告"])
        self.assertEqual([row[3] for row in seen["rows"]], ["events.json", "conversations.json"])
        self.assertIn("起動前に直してください", window.status.get())


class DiagnosticsOpenEditorButtonTests(unittest.TestCase):
    """「対応するエディターを開く」ボタンの有効・無効と、押したときの起動を確かめる。"""

    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk を開けません: {error}")
        self.root.withdraw()
        ui_theme.apply(self.root)
        self.manifest = load_project_manifest(PROJECT_DIR / "engine_project.json")

    def tearDown(self):
        self.root.destroy()

    def open_dialog(self, diagnostics, manifest, open_editor, launchable_ids=None):
        """ダイアログを開き、ボタンの状態を読み、行を選び直してから閉じる。"""
        seen: dict[str, list[tuple[str, bool]]] = {"states": []}

        def inspect():
            window = next(w for w in self.root.winfo_children() if isinstance(w, tk.Toplevel))
            table = find(window, "Treeview")[0]
            rows = table.get_children()
            button = next(b for b in find(window, "TButton") if b.cget("text") == OPEN_EDITOR_LABEL)

            def select(row):
                table.selection_set(rows[row])
                table.event_generate("<<TreeviewSelect>>")
                window.update()

            seen["states"].append(("first", button.instate(["disabled"])))
            select(1)
            seen["states"].append(("second", button.instate(["disabled"])))
            select(0)
            if not button.instate(["disabled"]):
                button.invoke()
            next(b for b in find(window, "TButton") if b.cget("text") == "閉じる").invoke()

        self.root.after(80, inspect)
        show_diagnostics(
            self.root,
            "テスト",
            diagnostics,
            manifest=manifest,
            open_editor=open_editor,
            launchable_ids=launchable_ids,
        )
        return seen

    def test_button_is_enabled_only_for_rows_with_an_editor_and_opens_it(self):
        items = [
            Diagnostic(ERROR, "event_tag_missing", "タグがありません", "events.json"),
            Diagnostic(ERROR, "manifest_invalid", "読めません", "engine_project.json"),
        ]
        opened: list[str] = []
        seen = self.open_dialog(items, self.manifest, opened.append)
        self.assertEqual(seen["states"], [("first", False), ("second", True)])
        self.assertEqual(opened, ["conversation_event"])

    def test_button_is_disabled_without_a_manifest(self):
        items = [
            Diagnostic(ERROR, "event_tag_missing", "タグがありません", "events.json"),
            Diagnostic(ERROR, "manifest_invalid", "読めません", "engine_project.json"),
        ]
        opened: list[str] = []
        seen = self.open_dialog(items, None, opened.append)
        self.assertEqual(seen["states"], [("first", True), ("second", True)])
        self.assertEqual(opened, [])

    def test_button_is_disabled_for_an_editor_that_cannot_be_launched(self):
        items = [
            Diagnostic(ERROR, "event_tag_missing", "タグがありません", "events.json"),
            Diagnostic(ERROR, "manifest_invalid", "読めません", "engine_project.json"),
        ]
        opened: list[str] = []
        # 対応するエディターの ID（conversation_event）が起動できない集合にあるので、押せない
        seen = self.open_dialog(
            items, self.manifest, opened.append, launchable_ids=frozenset({"character"})
        )
        self.assertEqual(seen["states"], [("first", True), ("second", True)])
        self.assertEqual(opened, [])
