import sys
import tkinter as tk
import unittest
from pathlib import Path
from tkinter import ttk

PROJECT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_DIR))

from character_editor import CharacterEditor
from conversation_editor import ConversationEditor
from engine import ui_theme
from engine.main_window import MainWindow
from engine.manifest_loader import load_project_manifest
from engine.process_launcher import ProcessLauncher
from object_editor import ObjectEditor

MAX_BACKGROUND_LUMINANCE = 0.1
# ユーザーが選んだ色をそのまま見せる部品は、テーマの対象外
USER_COLOR_WIDGETS = {"Button"}


def luminance(color: str) -> float:
    ratio = ui_theme.contrast_ratio("#ffffff", color)
    return 1.05 / ratio - 0.05


def widgets_of(root: tk.Misc):
    for child in root.winfo_children():
        yield child
        yield from widgets_of(child)


def open_root(case: unittest.TestCase) -> tk.Tk:
    try:
        return tk.Tk()
    except tk.TclError as error:
        case.skipTest(f"Tk を開けません: {error}")
        raise


class ContrastTests(unittest.TestCase):
    def test_readable_pairs_meet_body_text_contrast(self):
        for foreground, background in ui_theme.READABLE_PAIRS:
            with self.subTest(foreground=foreground, background=background):
                self.assertGreaterEqual(ui_theme.contrast_ratio(foreground, background), 4.5)

    def test_contrast_ratio_known_values(self):
        self.assertAlmostEqual(ui_theme.contrast_ratio("#ffffff", "#000000"), 21.0, places=1)
        self.assertAlmostEqual(ui_theme.contrast_ratio("#777777", "#777777"), 1.0, places=2)


class ApplyThemeTests(unittest.TestCase):
    def test_ttk_styles_are_dark(self):
        root = open_root(self)
        try:
            style = ui_theme.apply_theme(root)
            for name in ("TFrame", "TLabel", "TButton", "TLabelframe", "TScrollbar", "TScale"):
                self.assertLess(
                    luminance(style.lookup(name, "background")), MAX_BACKGROUND_LUMINANCE
                )
            for name in ("TEntry", "TCombobox", "TSpinbox"):
                self.assertLess(
                    luminance(style.lookup(name, "fieldbackground")), MAX_BACKGROUND_LUMINANCE
                )
            for name in ("Muted.TLabel", "Status.TLabel", "Title.TLabel"):
                self.assertGreaterEqual(
                    ui_theme.contrast_ratio(style.lookup(name, "foreground"), ui_theme.BG), 4.5
                )
        finally:
            root.destroy()

    def test_tk_widgets_follow_theme(self):
        root = open_root(self)
        try:
            ui_theme.apply_theme(root)
            listbox = tk.Listbox(root)
            text = tk.Text(root)
            canvas = tk.Canvas(root)
            self.assertEqual(listbox.cget("background"), ui_theme.SURFACE)
            self.assertEqual(text.cget("background"), ui_theme.SURFACE)
            self.assertEqual(canvas.cget("background"), ui_theme.BG)
            self.assertEqual(root.cget("background"), ui_theme.BG)
        finally:
            root.destroy()


class WindowThemeTests(unittest.TestCase):
    def assert_no_light_widgets(self, root: tk.Tk) -> None:
        root.update()
        style = ttk.Style(root)
        checked = 0
        for widget in widgets_of(root):
            kind = widget.winfo_class()
            if kind in USER_COLOR_WIDGETS:
                continue
            if isinstance(widget, ttk.Widget):
                style_name = str(widget.cget("style")) or kind
                option = (
                    "fieldbackground"
                    if kind in {"TEntry", "TCombobox", "TSpinbox"}
                    else "background"
                )
                color = style.lookup(style_name, option)
            else:
                color = widget.cget("background")
            if not color:
                continue
            checked += 1
            r, g, b = (value // 257 for value in widget.winfo_rgb(color))
            self.assertLess(
                luminance(f"#{r:02x}{g:02x}{b:02x}"),
                MAX_BACKGROUND_LUMINANCE,
                f"{widget} ({kind}) の背景 {color} が明るすぎます",
            )
        self.assertGreater(checked, 5)

    def test_every_window_opens_dark(self):
        manifest = load_project_manifest(PROJECT_DIR / "engine_project.json")
        builders = {
            "engine": lambda root: MainWindow(root, manifest, ProcessLauncher(manifest)),
            "object": ObjectEditor,
            "conversation": ConversationEditor,
            "character": CharacterEditor,
        }
        for name, build in builders.items():
            with self.subTest(window=name):
                root = open_root(self)
                try:
                    build(root)
                    self.assert_no_light_widgets(root)
                finally:
                    root.destroy()


if __name__ == "__main__":
    unittest.main()
