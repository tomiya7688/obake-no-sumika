"""The object editor stays usable when its window is shorter than its panels (Issue #131)."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import cast
from unittest import mock

PROJECT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_DIR))

from tests.tk_support import require_tk

require_tk()

import tkinter as tk
from tkinter import ttk

import object_editor
from engine.scroll_frame import ScrollFrame

LIBRARY_BUTTON = "選択した画像を住処に挿入"
# 768pxの画面の作業領域（約728px）とタイトルバー（約31px）。
WORK_AREA_HEIGHT_PX = 728
TITLE_BAR_PX = 31


# {"責務": "テスト用の擬似マウスホイールイベントを作る", "処理": "与えた属性を持つ SimpleNamespace を tk.Event として扱う型に変換する", "引数": ["fields: widget・delta・state・num などのイベント属性"], "戻り値": ["ScrollFrame._on_wheel に渡せる擬似イベント"]}
def wheel_event(**fields: object) -> "tk.Event[tk.Misc]":
    return cast("tk.Event[tk.Misc]", SimpleNamespace(**fields))


def find_button(widget: tk.Misc, text: str):
    if isinstance(widget, ttk.Button) and str(widget.cget("text")) == text:
        return widget
    for child in widget.winfo_children():
        found = find_button(child, text)
        if found is not None:
            return found
    return None


def all_buttons(widget: tk.Misc):
    if isinstance(widget, ttk.Button):
        yield widget
    for child in widget.winfo_children():
        yield from all_buttons(child)


class ObjectEditorScrollTests(unittest.TestCase):
    def setUp(self) -> None:
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"Tk display unavailable: {exc}")
        self.addCleanup(self.root.destroy)
        # A real modal dialog would block a headless run forever.
        with mock.patch.object(object_editor, "messagebox"):
            self.editor = object_editor.ObjectEditor(self.root)
        self.area = self.editor.scroll_area

    def resize(self, width: int, height: int) -> None:
        self.root.geometry(f"{width}x{height}")
        self.root.update()

    def visible_in_canvas(self, widget: tk.Misc) -> bool:
        canvas = self.area.canvas
        top = widget.winfo_rooty()
        bottom = top + widget.winfo_height()
        left = widget.winfo_rootx()
        right = left + widget.winfo_width()
        return (
            canvas.winfo_rooty() <= top
            and bottom <= canvas.winfo_rooty() + canvas.winfo_height()
            and canvas.winfo_rootx() <= left
            and right <= canvas.winfo_rootx() + canvas.winfo_width()
        )

    def reachable(self, widget: tk.Misc) -> bool:
        """Can the widget be shown completely by scrolling to some corner?"""
        for x in (0.0, 1.0):
            for y in (0.0, 1.0):
                self.area.canvas.xview_moveto(x)
                self.area.canvas.yview_moveto(y)
                self.root.update()
                if self.visible_in_canvas(widget):
                    return True
        return False

    # {"責務": "最小高さが768px画面の作業領域に収まることを確認する", "処理": "最小高さにタイトルバー分を足し、作業領域の高さ以下か調べる", "引数": [], "戻り値": []}
    def test_minimum_height_fits_a_768_pixel_screen(self) -> None:
        _, min_height = self.root.minsize()
        self.assertLessEqual(min_height + TITLE_BAR_PX, WORK_AREA_HEIGHT_PX)

    # {"責務": "全操作ボタンが最小サイズで届くことを確認する", "処理": "最小サイズなどの複数の大きさでボタンをスクロールして表示できるか調べる", "引数": [], "戻り値": []}
    def test_every_button_is_reachable_at_the_minimum_size(self) -> None:
        min_width, min_height = self.root.minsize()
        for width, height in ((1380, 860), (min_width, min_height), (min_width, 400)):
            self.resize(width, height)
            for button in all_buttons(self.root):
                with self.subTest(size=f"{width}x{height}", button=str(button.cget("text"))):
                    self.assertTrue(self.reachable(button))

    # {"責務": "右パネルの2つの一覧が最小サイズで届くことを確認する", "処理": "最小サイズと短い高さで各一覧をスクロールして表示できるか調べる", "引数": [], "戻り値": []}
    def test_every_list_is_reachable_at_the_minimum_size(self) -> None:
        # 右パネルの「置かれているもの」「保存済み」の一覧にも届くことを確認する（Issue #131）。
        min_width, min_height = self.root.minsize()
        lists = (self.editor.placement_list, self.editor.library_list)
        for width, height in ((min_width, min_height), (min_width, 400)):
            self.resize(width, height)
            for widget in lists:
                with self.subTest(size=f"{width}x{height}", widget=str(widget)):
                    self.assertTrue(self.reachable(widget))

    def roomy_size(self) -> tuple[int, int]:
        """A window bigger than the content needs (it depends on the platform font)."""
        self.root.update()
        body = self.area.body
        return body.winfo_reqwidth() + 80, body.winfo_reqheight() + 80

    def test_horizontal_scroll_bar_appears_only_when_the_window_is_too_narrow(self) -> None:
        width, height = self.roomy_size()
        self.resize(width, height)
        self.assertFalse(self.area.hscrollbar_visible)
        self.resize(width - 300, height)
        self.assertTrue(self.area.hscrollbar_visible)
        self.resize(width, height)
        self.assertFalse(self.area.hscrollbar_visible)

    # {"責務": "Shift+ホイールで横へ送れることを確認する", "処理": "横に余白がある窓で横方向のホイールイベントを流し、横だけ動くか調べる", "引数": [], "戻り値": []}
    def test_shift_wheel_scrolls_sideways(self) -> None:
        width, height = self.roomy_size()
        self.resize(width - 300, height)
        canvas = self.area.canvas
        event = wheel_event(widget=self.area.body, delta=-120, state=0x1, num=0)
        self.area._on_wheel(event)
        self.root.update()
        self.assertGreater(canvas.xview()[0], 0)
        self.assertEqual(canvas.yview()[0], 0.0)

    def test_the_library_button_is_found_and_reachable_in_a_short_window(self) -> None:
        button = find_button(self.root, LIBRARY_BUTTON)
        self.assertIsNotNone(button)
        width, _ = self.roomy_size()
        self.resize(width, 400)
        self.assertTrue(self.reachable(button))

    def test_scroll_bar_appears_only_when_the_window_is_too_short(self) -> None:
        width, height = self.roomy_size()
        self.resize(width, height)
        self.assertFalse(self.area.scrollbar_visible)
        self.resize(width, 400)
        self.assertTrue(self.area.scrollbar_visible)
        self.resize(width, height)
        self.assertFalse(self.area.scrollbar_visible)

    # {"責務": "ホイールがパネルだけを動かし、一覧やCtrl+ホイールは動かさないことを確認する", "処理": "対象別にホイールイベントを流して縦スクロール位置の変化を比べる", "引数": [], "戻り値": []}
    def test_wheel_scrolls_the_panels_but_not_lists_or_ctrl_zoom(self) -> None:
        self.resize(1160, 400)
        canvas = self.area.canvas

        # {"責務": "テスト用の1回分のホイール操作を行う", "処理": "擬似イベントを作って _on_wheel に渡し、描画を更新する", "引数": ["widget: 発生元", "delta: 回転量", "state: 修飾キー", "num: X11のボタン番号"], "戻り値": []}
        def wheel(widget, delta=0, state=0, num=0):
            self.area._on_wheel(wheel_event(widget=widget, delta=delta, state=state, num=num))
            self.root.update()

        body = self.editor.scroll_area.body
        wheel(body, delta=-120)  # Windows / macOS: wheel down
        scrolled = canvas.yview()[0]
        self.assertGreater(scrolled, 0)
        wheel(self.editor.placement_list, delta=-120)  # lists scroll themselves
        wheel(body, delta=-120, state=0x4)  # Ctrl+wheel is the zoom
        self.assertEqual(canvas.yview()[0], scrolled)
        wheel(body, delta=120)  # wheel up
        self.assertLess(canvas.yview()[0], scrolled)
        canvas.yview_moveto(0.0)
        wheel(body, num=5)  # X11: button 5 is wheel down
        self.assertGreater(canvas.yview()[0], 0)
        wheel(body, num=4)  # X11: button 4 is wheel up
        self.assertEqual(canvas.yview()[0], 0.0)

    # {"責務": "ホイールの束縛が自分の窓だけに限られ、破棄後は無視されることを確認する", "処理": "別窓の束縛を調べ、破棄済みの窓へイベントを流して例外が出ないか確かめる", "引数": [], "戻り値": []}
    def test_the_wheel_is_bound_to_its_own_window_only(self) -> None:
        # Not bind_all: a second window must not have our handler, and a frame
        # that has been destroyed must ignore wheel events that still arrive.
        other = tk.Toplevel(self.root)
        self.addCleanup(other.destroy)
        self.assertEqual(other.bind("<MouseWheel>"), "")
        self.assertNotEqual(self.root.bind("<MouseWheel>"), "")
        self.resize(1160, 400)
        gone = self.editor.scroll_area
        event = wheel_event(widget=gone.body, delta=-120, state=0, num=0)
        gone.destroy()
        gone._on_wheel(event)  # must not raise

    def test_body_fills_the_window_when_it_is_tall_enough(self) -> None:
        window = tk.Toplevel(self.root)
        self.addCleanup(window.destroy)
        window.geometry("900x700")
        frame = ScrollFrame(window)
        child = ttk.Frame(frame.body, height=50)
        child.pack(fill="both", expand=True)
        frame.pack(fill="both", expand=True)
        window.update()
        self.assertGreaterEqual(frame.body.winfo_width(), frame.canvas.winfo_width())
        self.assertGreaterEqual(frame.body.winfo_height(), frame.canvas.winfo_height())
        self.assertFalse(frame.scrollbar_visible)


if __name__ == "__main__":
    unittest.main()
