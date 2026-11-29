import sys
import tkinter as tk
import unittest
from pathlib import Path
from tkinter import ttk

PROJECT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_DIR))

from object_editor import ObjectEditor


class ObjectEditorLayoutTests(unittest.TestCase):
    def open_editor(self, width: int, height: int) -> tuple[tk.Tk, ObjectEditor]:
        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk を開けません: {error}")
        editor = ObjectEditor(root)
        root.geometry(f"{width}x{height}")
        root.update()
        return root, editor

    def widget_bottom_in_canvas(self, editor: ObjectEditor, widget: tk.Misc) -> int:
        """右パネル内の座標で、部品の下端を返す。"""
        panel = editor.library_list.master
        return widget.winfo_rooty() - panel.winfo_rooty() + widget.winfo_height()

    def test_all_right_panel_widgets_are_reachable_at_minimum_size(self):
        root, editor = self.open_editor(1160, 720)
        try:
            canvas = editor.panel_canvas
            region = [int(value) for value in str(canvas.cget("scrollregion")).split()]
            content_height = region[3] - region[1]
            view_height = canvas.winfo_height()
            targets = [
                editor.placement_list,
                editor.library_list,
                editor.library_list.master.winfo_children()[-1],
            ]
            for target in targets:
                self.assertLessEqual(self.widget_bottom_in_canvas(editor, target), content_height)
            # 内容が表示領域より高いので、最下端までスクロールできる
            self.assertGreater(content_height, view_height)
            canvas.yview_moveto(1.0)
            root.update()
            last_button = editor.library_list.master.winfo_children()[-1]
            visible_bottom = canvas.winfo_rooty() + canvas.winfo_height()
            self.assertLessEqual(
                last_button.winfo_rooty() + last_button.winfo_height(), visible_bottom
            )
            self.assertGreaterEqual(last_button.winfo_rooty(), canvas.winfo_rooty())
        finally:
            root.destroy()

    def collect_buttons(self, widget: tk.Misc) -> list[ttk.Button]:
        found: list[ttk.Button] = []
        for child in widget.winfo_children():
            if isinstance(child, ttk.Button):
                found.append(child)
            found.extend(self.collect_buttons(child))
        return found

    def check_right_panel_buttons_fit_width(self, width: int, height: int) -> None:
        root, editor = self.open_editor(width, height)
        try:
            panel = editor.library_list.master
            buttons = self.collect_buttons(panel)
            self.assertGreaterEqual(len(buttons), 5)
            for button in buttons:
                right = button.winfo_rootx() - panel.winfo_rootx() + button.winfo_width()
                self.assertGreaterEqual(button.winfo_width(), button.winfo_reqwidth())
                self.assertLessEqual(
                    right,
                    panel.winfo_width(),
                    f"{button.cget('text')!r} が右パネル({panel.winfo_width()}px)からはみ出しています",
                )
        finally:
            root.destroy()

    def test_right_panel_buttons_fit_width_at_initial_size(self):
        self.check_right_panel_buttons_fit_width(1380, 860)


if __name__ == "__main__":
    unittest.main()
