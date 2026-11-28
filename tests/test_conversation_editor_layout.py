import sys
import tkinter as tk
import unittest
from pathlib import Path
from tkinter import ttk

PROJECT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_DIR))

from conversation_editor import ConversationEditor


def collect_buttons(widget: tk.Misc) -> list[ttk.Button]:
    found: list[ttk.Button] = []
    for child in widget.winfo_children():
        if isinstance(child, ttk.Button):
            found.append(child)
        found.extend(collect_buttons(child))
    return found


class ConversationEditorLayoutTests(unittest.TestCase):
    def check_buttons_fit(self, width: int, height: int) -> None:
        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk を開けません: {error}")
        try:
            editor = ConversationEditor(root)
            root.geometry(f"{width}x{height}")
            root.update()
            for frame in (editor.conversation_buttons, editor.step_buttons):
                frame_width = frame.winfo_width()
                buttons = collect_buttons(frame)
                self.assertEqual(len(buttons), 4)
                for button in buttons:
                    right = button.winfo_x() + button.winfo_width()
                    self.assertTrue(button.winfo_viewable())
                    self.assertGreaterEqual(button.winfo_width(), button.winfo_reqwidth())
                    self.assertLessEqual(
                        right,
                        frame_width,
                        f"{button.cget('text')!r} が {frame_width}px の枠からはみ出しています",
                    )
        finally:
            root.destroy()

    def test_buttons_fit_at_initial_size(self):
        self.check_buttons_fit(1180, 680)

    def test_buttons_fit_at_minimum_size(self):
        self.check_buttons_fit(960, 560)


if __name__ == "__main__":
    unittest.main()
