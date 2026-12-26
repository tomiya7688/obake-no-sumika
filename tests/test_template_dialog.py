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
from engine.template_dialog import choose_template, describe_destination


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

    def toplevel(self) -> tk.Toplevel:
        return next(w for w in self.root.winfo_children() if isinstance(w, tk.Toplevel))

    def press(self, *steps: str | tuple[str, str]) -> None:
        # 各手順を 100ms 間隔で実行する。タプルなら先にコンボボックスを選ぶ
        for index, step in enumerate(steps):
            text, select = (step, None) if isinstance(step, str) else step
            self.root.after(50 + index * 100, self._act, text, select)

    def _act(self, text: str, select: str | None) -> None:
        window = self.toplevel()
        if select:
            find(window, "TCombobox")[0].set(select)
        next(b for b in find(window, "TButton") if b.cget("text") == text).invoke()

    def test_accept_returns_selected_template_id_after_confirm(self):
        self.press(("作成", "観察ゲーム（2キャラクター）"), "作成")
        self.assertEqual(choose_template(self.root, self.templates, "minimal"), "observation")

    def test_default_is_selected_when_confirmed_immediately(self):
        self.press("作成", "作成")
        self.assertEqual(choose_template(self.root, self.templates, "minimal"), "minimal")

    def test_cancel_on_selection_page_returns_none(self):
        self.press("キャンセル")
        self.assertIsNone(choose_template(self.root, self.templates, "minimal"))

    def test_back_returns_to_selection_and_keeps_choice(self):
        # 戻る → 選択画面に「キャンセル」があり、選んだテンプレートは残ったまま
        self.press(("作成", "観察ゲーム（2キャラクター）"), "戻る", "キャンセル")
        self.assertIsNone(choose_template(self.root, self.templates, "minimal"))

    def test_confirm_page_shows_full_path_name_and_template(self):
        destination = Path("sample_parent")
        seen: list[str] = []

        def inspect() -> None:
            window = self.toplevel()
            seen.extend(str(label.cget("text")) for label in find(window, "TLabel"))
            self._act("戻る", None)

        self.root.after(50, self._act, "作成", None)
        self.root.after(100, inspect)
        self.root.after(150, self._act, "キャンセル", None)
        choose_template(
            self.root,
            self.templates,
            "minimal",
            project_name="my_game",
            destination=destination,
        )
        expected = str(destination.resolve() / "my_game")
        self.assertIn(expected, seen)
        self.assertIn("my_game", seen)
        minimal_label = next(t.label for t in self.templates if t.id == "minimal")
        self.assertIn(minimal_label, seen)


class DescribeDestinationTests(unittest.TestCase):
    def test_unspecified_destination_or_name(self):
        self.assertEqual(describe_destination("my_game", None), "（未指定）")
        self.assertEqual(describe_destination("  ", Path("x")), "（未指定）")

    def test_name_is_cleaned_like_creator(self):
        expected = str(Path("x").resolve() / "a_b")
        self.assertEqual(describe_destination("a/b", Path("x")), expected)

    def test_name_that_cleans_to_empty_is_reported(self):
        self.assertEqual(describe_destination(" . ", Path("x")), "プロジェクト名が不正です")


if __name__ == "__main__":
    unittest.main()
