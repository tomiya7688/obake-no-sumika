import json
import sys
import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from unittest.mock import patch

PROJECT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_DIR))

from engine import ui_theme
from engine.diagnostics_dialog import show_diagnostics, summary_text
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
        with patch("engine.main_window.show_diagnostics") as shown:
            self.window._diagnose_project()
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
        with patch("engine.main_window.show_diagnostics") as shown:
            self.window._diagnose_project()
        self.assertEqual([d.code for d in shown.call_args.args[2]], ["event_tag_missing"])
        self.assertIn("起動前に直してください", self.window.status.get())


if __name__ == "__main__":
    unittest.main()
