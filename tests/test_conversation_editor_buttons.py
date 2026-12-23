"""The conversation editor's button rows must fit their columns (Issue #133)."""

import sys
import unittest
from pathlib import Path
from unittest import mock

PROJECT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_DIR))

from tests.tk_support import require_tk

require_tk()

import tkinter as tk
from tkinter import ttk

import conversation_editor


# {
#   "責務": "ウィジェット以下の ttk.Button を深さ優先で列挙する",
#   "処理": "widget 自身が Button なら返し、子を再帰的に同じ手順で処理する",
#   "引数": {"widget": "探索の起点となるTkウィジェット"},
#   "戻り値": "ttk.Button を順に返すジェネレーター"
# }
def buttons(widget: tk.Misc):
    if isinstance(widget, ttk.Button):
        yield widget
    for child in widget.winfo_children():
        yield from buttons(child)


# {
#   "責務": "ボタンを含む列の枠（会話デッキ等の LabelFrame）を探す",
#   "処理": "親を上へたどり、最初に現れる ttk.LabelFrame を返す",
#   "引数": {"button": "列を探すボタン"},
#   "戻り値": "ボタンが属する ttk.LabelFrame"
# }
def owning_column(button: tk.Misc) -> ttk.LabelFrame:
    widget: tk.Misc | None = button.master
    while widget is not None and not isinstance(widget, ttk.LabelFrame):
        widget = widget.master
    assert isinstance(widget, ttk.LabelFrame)
    return widget


class ConversationEditorButtonTests(unittest.TestCase):
    def setUp(self) -> None:
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"Tk display unavailable: {exc}")
        self.addCleanup(self.root.destroy)
        # A real modal dialog would block a headless run forever.
        with mock.patch.object(conversation_editor, "messagebox"):
            self.editor = conversation_editor.ConversationEditor(self.root)

    # {
    #   "責務": "初期サイズと最小サイズで、全ボタンが所属する列の枠内に収まることを確かめる",
    #   "処理": "各サイズで窓を設定して描画し、ボタンの右端が列の枠の右端以内かを判定する",
    #   "引数": {"root": "エディターを載せたTkルート"},
    #   "戻り値": "[]（失敗時は assert で例外を投げる）"
    # }
    def assert_buttons_fit(self, root: tk.Tk) -> None:
        min_width, min_height = root.minsize()
        self.assertGreater(min_width, 1, "the editor must set a minimum window size")
        # Explicit sizes first: a size below the minimum is raised to it by Tk,
        # so the minimum itself is checked as well.
        for width, height in ((1180, 680), (960, 560), (min_width, min_height)):
            root.geometry(f"{width}x{height}")
            root.update()
            self.assertGreaterEqual(root.winfo_width(), min(width, min_width))
            all_buttons = list(buttons(root))
            self.assertGreaterEqual(len(all_buttons), 9)  # 4 + 4 + save
            for button in all_buttons:
                column = owning_column(button)
                left = button.winfo_rootx() - column.winfo_rootx()
                right = left + button.winfo_width()
                with self.subTest(size=f"{width}x{height}", button=str(button.cget("text"))):
                    self.assertTrue(button.winfo_ismapped())
                    self.assertGreaterEqual(button.winfo_width(), button.winfo_reqwidth())
                    self.assertGreaterEqual(button.winfo_height(), button.winfo_reqheight())
                    # The button must sit inside its own column, not only inside the window.
                    self.assertGreaterEqual(left, 0)
                    self.assertLessEqual(right, column.winfo_width())
                    # 列自体もウィンドウの内側に収まることを確認する
                    column_left = column.winfo_rootx() - root.winfo_rootx()
                    self.assertGreaterEqual(column_left, 0)
                    self.assertLessEqual(column_left + column.winfo_width(), root.winfo_width())

    def test_save_button_survives_a_long_status_message(self) -> None:
        min_width, min_height = self.root.minsize()
        self.root.geometry(f"{min_width}x{min_height}")
        self.editor.status_var.set("保存しました。次回ゲーム起動時から反映されます。" * 3)
        self.root.update()
        save = next(b for b in buttons(self.root) if str(b.cget("text")) == "JSONへ保存")
        self.assertTrue(save.winfo_ismapped())
        self.assertGreaterEqual(save.winfo_width(), save.winfo_reqwidth())

    def test_every_button_is_fully_visible_at_initial_and_minimum_size(self) -> None:
        self.assert_buttons_fit(self.root)

    def test_buttons_fit_columns_when_tk_scaling_is_larger(self) -> None:
        # A larger Windows display scale enlarges the default font, so the
        # requested button widths grow. Rebuild at 1.5x and check the same rules.
        root = tk.Tk()
        self.addCleanup(root.destroy)
        root.tk.call("tk", "scaling", 1.5 * float(root.tk.call("tk", "scaling")))
        with mock.patch.object(conversation_editor, "messagebox"):
            conversation_editor.ConversationEditor(root)
        root.geometry("1180x680")
        root.update()
        # The initial window must keep its size; the editor only grows it when needed.
        self.assertEqual((root.winfo_width(), root.winfo_height()), (1180, 680))
        self.assert_buttons_fit(root)


if __name__ == "__main__":
    unittest.main()
