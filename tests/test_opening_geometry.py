"""窓が画面に収まる大きさと位置で開くことを確かめる（Issue #131）。"""

import re
import sys
import unittest
from pathlib import Path
from unittest import mock

PROJECT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_DIR))

from tests.tk_support import require_tk

require_tk()

import tkinter as tk

import character_editor
import conversation_editor
import object_editor
from engine.scroll_frame import opening_geometry

# 768pxの画面の作業領域（約728px）とタイトルバー（約31px）。
WORK_AREA_HEIGHT_PX = 728
TITLE_BAR_PX = 31
GEOMETRY = re.compile(r"(\d+)x(\d+)\+(-?\d+)\+(-?\d+)")


# {
#   "責務": "Tk の geometry 文字列を幅・高さ・x・y に分ける",
#   "処理": "正規表現で WxH+X+Y を読み、整数の組にする",
#   "引数": {"text": "Tk が返した geometry 文字列"},
#   "戻り値": "(幅, 高さ, x, y) の整数の組"
# }
def parse_geometry(text: str) -> tuple[int, int, int, int]:
    match = GEOMETRY.fullmatch(text)
    assert match is not None, text
    width, height, x, y = (int(part) for part in match.groups())
    return width, height, x, y


class OpeningGeometryPureTests(unittest.TestCase):
    # {
    #   "責務": "画面の大きさごとに、開く時の geometry 文字列が期待どおりかを確かめる",
    #   "処理": "1920x1080 は位置なし、小さい画面は高さ・幅を収めて上端・中央に置く。幅だけ足りない時と最小サイズ優先も確かめる",
    #   "引数": {},
    #   "戻り値": "[]（失敗時は assert で例外を投げる）"
    # }
    def test_large_screen_keeps_size_and_lets_os_place_window(self) -> None:
        self.assertEqual(opening_geometry(1380, 860, 1160, 680, 1920, 1080), "1380x860")
        self.assertEqual(opening_geometry(1180, 680, 960, 560, 1920, 1080), "1180x680")
        self.assertEqual(opening_geometry(920, 620, 820, 560, 1920, 1080), "920x620")

    def test_768_screen_fits_height_and_centers_at_top(self) -> None:
        self.assertEqual(opening_geometry(1380, 860, 1160, 680, 1366, 768), "1350x688+0+0")
        self.assertEqual(opening_geometry(920, 620, 820, 560, 1366, 768), "920x620+215+0")

    def test_720_screen_fits_both_sides(self) -> None:
        self.assertEqual(opening_geometry(1380, 860, 1160, 680, 1280, 720), "1264x680+0+0")

    def test_narrow_screen_fits_width_when_minimum_allows(self) -> None:
        self.assertEqual(opening_geometry(1180, 680, 960, 560, 1100, 900), "1084x680+0+0")

    def test_minimum_wins_when_screen_is_smaller_than_minimum(self) -> None:
        self.assertEqual(opening_geometry(1380, 860, 1160, 680, 800, 600), "1160x680+0+0")


class OpeningGeometryEditorTests(unittest.TestCase):
    # {
    #   "責務": "3つのエディターを実際の Tk で、画面の大きさを差し替えて開けることを確かめる",
    #   "処理": "Tk が無い環境は skip する。各テストでルートを作り、画面の大きさを差し替えてから窓を作る",
    #   "引数": {},
    #   "戻り値": "[]（失敗時は assert で例外を投げる）"
    # }
    def make_root(self, width: int, height: int) -> tk.Tk:
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"Tk display unavailable: {exc}")
        self.addCleanup(root.destroy)
        # 画面の大きさだけを差し替える。開く前に設定しておく。
        patch_width = mock.patch.object(root, "winfo_screenwidth", return_value=width)
        patch_height = mock.patch.object(root, "winfo_screenheight", return_value=height)
        patch_width.start()
        patch_height.start()
        self.addCleanup(patch_width.stop)
        self.addCleanup(patch_height.stop)
        return root

    # {
    #   "責務": "窓を開いた後の大きさと位置を読む",
    #   "処理": "描画を進めて geometry を読み、幅・高さ・x・y に分ける",
    #   "引数": {"root": "エディターを載せた Tk ルート"},
    #   "戻り値": "(幅, 高さ, x, y) の整数の組"
    # }
    def opened(self, root: tk.Tk) -> tuple[int, int, int, int]:
        root.update()
        return parse_geometry(root.geometry())

    def test_object_editor_fits_768_screen(self) -> None:
        root = self.make_root(1366, 768)
        with mock.patch.object(object_editor, "messagebox"):
            object_editor.ObjectEditor(root)
        width, height, x, y = self.opened(root)
        self.assertLessEqual(height + TITLE_BAR_PX, WORK_AREA_HEIGHT_PX)
        self.assertEqual(y, 0)
        self.assertLessEqual(width, 1366)
        self.assertGreaterEqual(x, 0)

    def test_object_editor_keeps_size_on_1080_screen(self) -> None:
        root = self.make_root(1920, 1080)
        with mock.patch.object(object_editor, "messagebox"):
            object_editor.ObjectEditor(root)
        width, height, _x, _y = self.opened(root)
        self.assertEqual((width, height), (1380, 860))

    def test_conversation_editor_fits_768_screen(self) -> None:
        root = self.make_root(1366, 768)
        with mock.patch.object(conversation_editor, "messagebox"):
            conversation_editor.ConversationEditor(root)
        width, height, x, y = self.opened(root)
        self.assertLessEqual(height + TITLE_BAR_PX, WORK_AREA_HEIGHT_PX)
        self.assertEqual(y, 0)
        # 内容が欠けない最小幅は字体で変わり、画面より広い時は最小幅を優先する。
        self.assertLessEqual(width, max(1366, root.minsize()[0]))
        self.assertGreaterEqual(x, 0)

    def test_conversation_editor_keeps_height_on_1080_screen(self) -> None:
        # 幅はフォントで変わるので固定値では比べず、高さだけを見る。
        root = self.make_root(1920, 1080)
        with mock.patch.object(conversation_editor, "messagebox"):
            conversation_editor.ConversationEditor(root)
        _width, height, _x, _y = self.opened(root)
        self.assertEqual(height, 680)

    def test_character_editor_fits_768_screen(self) -> None:
        root = self.make_root(1366, 768)
        character_editor.CharacterEditor(root)
        width, height, x, y = self.opened(root)
        self.assertLessEqual(height + TITLE_BAR_PX, WORK_AREA_HEIGHT_PX)
        self.assertEqual(y, 0)
        self.assertLessEqual(width, 1366)
        self.assertGreaterEqual(x, 0)

    def test_character_editor_keeps_size_on_1080_screen(self) -> None:
        root = self.make_root(1920, 1080)
        character_editor.CharacterEditor(root)
        width, height, _x, _y = self.opened(root)
        self.assertEqual((width, height), (920, 620))


if __name__ == "__main__":
    unittest.main()
