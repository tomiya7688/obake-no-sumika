import sys
import unittest
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_DIR))

from tests.tk_support import require_tk

require_tk()

import tkinter as tk

from engine import ui_theme
from engine.project_creator import ProjectCreator
from engine.template_dialog import choose_template


def find(widget: tk.Misc, kind: str) -> list:
    found = [widget] if widget.winfo_class() == kind else []
    for child in widget.winfo_children():
        found.extend(find(child, kind))
    return found


class TemplateDialogTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk を開けません: {error}")
        ui_theme.apply(self.root)
        self.templates = ProjectCreator().list_templates()

    def tearDown(self):
        self.root.destroy()

    def press(self, text: str, select: str | None = None) -> None:
        def act() -> None:
            window = next(w for w in self.root.winfo_children() if isinstance(w, tk.Toplevel))
            if select:
                find(window, "TCombobox")[0].set(select)
            next(b for b in find(window, "TButton") if b.cget("text") == text).invoke()

        self.root.after(50, act)

    def test_accept_returns_selected_template_id(self):
        self.press("作成", select="観察ゲーム（2キャラクター）")
        self.assertEqual(choose_template(self.root, self.templates, "minimal"), "observation")

    def test_default_is_selected_when_accepted_immediately(self):
        self.press("作成")
        self.assertEqual(choose_template(self.root, self.templates, "minimal"), "minimal")

    def test_cancel_returns_none(self):
        self.press("キャンセル")
        self.assertIsNone(choose_template(self.root, self.templates, "minimal"))


if __name__ == "__main__":
    unittest.main()
