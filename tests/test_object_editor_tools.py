import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest import mock

from PIL import Image

PROJECT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_DIR))

from tests.tk_support import require_tk

require_tk()

import object_editor
from object_editor import ObjectEditor


class ObjectEditorToolTests(unittest.TestCase):
    def make_editor(self, pixels: list[list[str | None]]) -> ObjectEditor:
        editor = ObjectEditor.__new__(ObjectEditor)
        editor.canvas_size = len(pixels)
        editor.pixels = [row[:] for row in pixels]
        return editor

    def test_fill_region_replaces_connected_area_only(self):
        editor = self.make_editor(
            [
                [None, None, "#000000"],
                [None, "#000000", "#000000"],
                ["#ffffff", "#ffffff", None],
            ]
        )

        filled = editor.fill_region(0, 0, None, "#ff0000")

        self.assertEqual(filled, 3)
        self.assertEqual(
            editor.pixels,
            [
                ["#ff0000", "#ff0000", "#000000"],
                ["#ff0000", "#000000", "#000000"],
                ["#ffffff", "#ffffff", None],
            ],
        )

    def test_fill_region_keeps_diagonal_area_separate(self):
        editor = self.make_editor(
            [
                [None, "#000000", None],
                ["#000000", None, "#000000"],
                [None, "#000000", None],
            ]
        )

        filled = editor.fill_region(0, 0, None, "#ff0000")

        self.assertEqual(filled, 1)
        self.assertEqual(editor.pixels[0][0], "#ff0000")
        self.assertIsNone(editor.pixels[1][1])

    def test_flipped_horizontal_reverses_each_row(self):
        pixels = [
            ["#111111", None, "#222222"],
            ["#333333", "#444444", None],
        ]

        self.assertEqual(
            ObjectEditor.flipped_horizontal(pixels),
            [
                ["#222222", None, "#111111"],
                [None, "#444444", "#333333"],
            ],
        )

    # {
    #   "責務": {
    #     "test_flipped_vertical_reverses_row_order": "上下反転が行の順序だけを入れ替えることを検証する"
    #   },
    #   "処理": [
    #     "2次元の画素配列を用意する",
    #     "flipped_vertical の結果を期待値と比べる"
    #   ],
    #   "引数": {},
    #   "戻り値": []
    # }
    def test_flipped_vertical_reverses_row_order(self):
        pixels: list[list[str | None]] = [
            ["#111111", None],
            ["#222222", "#333333"],
            [None, "#444444"],
        ]

        self.assertEqual(
            ObjectEditor.flipped_vertical(pixels),
            [
                [None, "#444444"],
                ["#222222", "#333333"],
                ["#111111", None],
            ],
        )

    # {
    #   "責務": {
    #     "test_rotated_clockwise_turns_square_canvas_right": "正方形のキャンバスを右へ90度回転することを検証する"
    #   },
    #   "処理": [
    #     "画素配列を用意する",
    #     "rotated_clockwise の結果を期待値と比べる"
    #   ],
    #   "引数": {},
    #   "戻り値": []
    # }
    def test_rotated_clockwise_turns_square_canvas_right(self):
        pixels: list[list[str | None]] = [
            ["a", "b", "c"],
            ["d", "e", "f"],
            ["g", "h", "i"],
        ]

        self.assertEqual(
            ObjectEditor.rotated_clockwise(pixels),
            [
                ["g", "d", "a"],
                ["h", "e", "b"],
                ["i", "f", "c"],
            ],
        )

    # {
    #   "責務": {
    #     "test_rotated_counterclockwise_turns_square_canvas_left": "正方形のキャンバスを左へ90度回転することを検証する"
    #   },
    #   "処理": [
    #     "画素配列を用意する",
    #     "rotated_counterclockwise の結果を期待値と比べる"
    #   ],
    #   "引数": {},
    #   "戻り値": []
    # }
    def test_rotated_counterclockwise_turns_square_canvas_left(self):
        pixels: list[list[str | None]] = [
            ["a", "b", "c"],
            ["d", "e", "f"],
            ["g", "h", "i"],
        ]

        self.assertEqual(
            ObjectEditor.rotated_counterclockwise(pixels),
            [
                ["c", "f", "i"],
                ["b", "e", "h"],
                ["a", "d", "g"],
            ],
        )

    def test_brush_cells_returns_centered_square(self):
        self.assertEqual(
            ObjectEditor.brush_cells(2, 2, 3, 6),
            [(1, 1), (2, 1), (3, 1), (1, 2), (2, 2), (3, 2), (1, 3), (2, 3), (3, 3)],
        )

    def test_brush_cells_clips_at_canvas_edges(self):
        self.assertEqual(
            ObjectEditor.brush_cells(0, 0, 5, 4),
            [(0, 0), (1, 0), (2, 0), (0, 1), (1, 1), (2, 1), (0, 2), (1, 2), (2, 2)],
        )

    ROOMS = ((960, 540), (1280, 720), (1920, 1080))

    def test_preview_conversion_follows_room_size(self):
        preview = (480, 270)
        for room in self.ROOMS:
            with self.subTest(room=room):
                scale = room[0] / preview[0]
                self.assertEqual(object_editor.preview_scale(room, preview), (scale, scale))
                center = (room[0] // 2, room[1] // 2)
                self.assertEqual(object_editor.preview_to_game(240, 135, room, preview), center)
                back = object_editor.game_to_preview(*center, room, preview)
                self.assertAlmostEqual(back[0], 240)
                self.assertAlmostEqual(back[1], 135)
                length = object_editor.game_length_to_preview(64 * scale, room, preview)
                self.assertAlmostEqual(length, 64)
                self.assertEqual(
                    object_editor.preview_to_game(-5, 999, room, preview), (0, room[1])
                )
                self.assertEqual(
                    object_editor.preview_to_game(-5, 999, room, preview, clamp=False),
                    (round(-5 * scale), round(999 * scale)),
                )

    def test_preview_click_and_drawing_round_trip(self):
        room, preview = (1920, 1080), (480, 270)
        for point in ((0, 0), (37, 201), (479, 269)):
            with self.subTest(point=point):
                game = object_editor.preview_to_game(*point, room, preview)
                back = object_editor.game_to_preview(*game, room, preview)
                self.assertAlmostEqual(back[0], point[0], delta=0.5)
                self.assertAlmostEqual(back[1], point[1], delta=0.5)

    class Var:
        def __init__(self, value=0):
            self.value = value

        def get(self):
            return self.value

        def set(self, value):
            self.value = value

    # {
    #   "責務": {
    #     "make_preview_editor": "プレビュー操作の検証用に、Tk を使わないエディタの偽物を作る"
    #   },
    #   "処理": [
    #     "ObjectEditor を __new__ で作る",
    #     "Var と Mock で必要な属性を置く"
    #   ],
    #   "引数": {
    #     "placements": "配置の一覧"
    #   },
    #   "戻り値": {
    #     "editor": "検証用のObjectEditor（偽の属性を持つ）"
    #   }
    # }
    def make_preview_editor(self, placements):
        # テスト用の偽の Var を代入するため、tk の型に縛られない Any で受ける。
        editor: Any = ObjectEditor.__new__(ObjectEditor)
        editor.placements = placements
        editor.selected_placement = None
        editor.dragging_placement = False
        editor.drag_offset = (0, 0)
        editor.x_var, editor.y_var = self.Var(), self.Var()
        editor.placement_list = mock.Mock()
        editor.redraw_preview = mock.Mock()
        editor.apply_selected_placement = mock.Mock()
        return editor

    def test_press_and_drag_use_the_room_scale(self):
        for room in self.ROOMS:
            scale = room[0] / 480
            with (
                self.subTest(room=room),
                mock.patch.object(object_editor, "GAME_SIZE", room),
                mock.patch.object(object_editor, "PREVIEW_SIZE", (480, 270)),
            ):
                editor = self.make_preview_editor([])
                editor.preview_press(SimpleNamespace(x=240, y=135))
                self.assertEqual(
                    (editor.x_var.get(), editor.y_var.get()), (room[0] // 2, room[1] // 2)
                )

                item = {"x": round(100 * scale), "y": round(50 * scale)}
                editor = self.make_preview_editor([item])
                with mock.patch.object(ObjectEditor, "placement_contains", return_value=True):
                    editor.preview_press(SimpleNamespace(x=102, y=50))
                self.assertEqual(editor.selected_placement, 0)
                self.assertEqual(editor.drag_offset, (item["x"] - round(102 * scale), 0))
                editor.preview_drag(SimpleNamespace(x=202, y=150))
                # The object keeps the grab offset from the cursor.
                self.assertEqual(
                    (item["x"], item["y"]),
                    (round(202 * scale) + editor.drag_offset[0], round(150 * scale)),
                )
                # Dragging past the right edge keeps the object against the edge.
                editor.preview_drag(SimpleNamespace(x=900, y=150))
                self.assertEqual(item["x"], room[0])

    def test_drawing_places_sprites_with_the_room_scale(self):
        # A tall sprite so a wrong vertical scale would show in the height and y.
        sprite = Image.new("RGBA", (10, 20), "white")
        for room in self.ROOMS:
            with self.subTest(room=room):
                scale = room[0] / 480
                item = {
                    "image": "x.png",
                    "x": round(240 * scale),
                    "y": round(135 * scale),
                    "width": round(40 * scale),
                    "visible": True,
                }
                editor = self.make_preview_editor([item])
                editor.redraw_preview = ObjectEditor.redraw_preview.__get__(editor)
                editor.current_preview_image = mock.Mock(return_value=None)
                editor.preview_canvas = mock.Mock()
                base = mock.Mock(wraps=Image.new("RGBA", (480, 270)))
                editor.preview_base = mock.Mock(copy=mock.Mock(return_value=base))
                with (
                    mock.patch.object(object_editor, "GAME_SIZE", room),
                    mock.patch.object(object_editor, "PREVIEW_SIZE", (480, 270)),
                    mock.patch.object(object_editor.Image, "open", return_value=sprite),
                    mock.patch.object(object_editor.ImageTk, "PhotoImage"),
                ):
                    editor.redraw_preview()
                pasted, position = base.alpha_composite.call_args.args
                self.assertEqual(pasted.size, (40, 80))
                # Sprites are drawn centered on the placement.
                self.assertEqual(position, (220, 95))

    def test_click_hit_test_uses_real_image_and_room_scale(self):
        # Clicks hit the same rounded preview box the sprite is drawn in.
        for room in self.ROOMS:
            with self.subTest(room=room):
                scale = room[0] / 480
                item = {
                    "image": "assets/kadoka.png",
                    "x": round(240 * scale),
                    "y": round(135 * scale),
                    "width": round(40 * scale),
                }
                with (
                    mock.patch.object(object_editor, "GAME_SIZE", room),
                    mock.patch.object(object_editor, "PREVIEW_SIZE", (480, 270)),
                ):
                    inside = self.make_preview_editor([item])
                    inside.preview_press(SimpleNamespace(x=245, y=135))
                    outside = self.make_preview_editor([item])
                    outside.preview_press(SimpleNamespace(x=300, y=135))
                self.assertEqual(inside.selected_placement, 0)
                self.assertIsNone(outside.selected_placement)

    # {
    #   "責務": {
    #     "test_tiny_sprite_edge_pixel_is_selectable": "小さいスプライトの端の画素が選択できることを検証する"
    #   },
    #   "処理": [
    #     "小さい画像を配置する",
    #     "端の画素をクリックして選択されることを確認する"
    #   ],
    #   "引数": {},
    #   "戻り値": []
    # }
    def test_tiny_sprite_edge_pixel_is_selectable(self):
        # 1280x720, width 8, center x=800 is drawn from preview x=298 (min 2 px wide);
        # its first drawn pixel must select it (CodeRabbit on PR #109).
        room = (1280, 720)
        item = {"image": "assets/kadoka.png", "x": 800, "y": 360, "width": 8}
        with (
            mock.patch.object(object_editor, "GAME_SIZE", room),
            mock.patch.object(object_editor, "PREVIEW_SIZE", (480, 270)),
        ):
            with Image.open(object_editor.PROJECT_DIR / str(item["image"])) as source:
                left, top, width, height = object_editor.preview_rect(800, 360, 8, source.size)
            self.assertEqual((left, width), (298, 3))
            for x in (left, left + width - 1):
                editor = self.make_preview_editor([item])
                editor.preview_press(SimpleNamespace(x=x, y=top))
                self.assertEqual(editor.selected_placement, 0, x)
            editor = self.make_preview_editor([item])
            editor.preview_press(SimpleNamespace(x=left + width, y=top))
            self.assertIsNone(editor.selected_placement)

    def make_saving_editor(self, problems: list[str]) -> ObjectEditor:
        editor = ObjectEditor.__new__(ObjectEditor)
        editor.placements = [{"id": "one"}]
        editor.load_problems = list(problems)
        editor.status_var = mock.Mock()
        return editor

    def test_save_placements_refuses_to_drop_problems_without_consent(self):
        editor = self.make_saving_editor(["配置2: x must be an integer"])
        with (
            mock.patch.object(object_editor.messagebox, "askyesno", return_value=False) as ask,
            mock.patch.object(object_editor.PLACEMENT_REPOSITORY, "save_editable") as save,
        ):
            self.assertFalse(editor.save_placements())
        ask.assert_called_once()
        save.assert_not_called()
        self.assertEqual(editor.load_problems, ["配置2: x must be an integer"])

    def test_save_placements_discards_problems_only_after_consent(self):
        editor = self.make_saving_editor(["配置2: x must be an integer"])
        with (
            mock.patch.object(object_editor.messagebox, "askyesno", return_value=True),
            mock.patch.object(object_editor.PLACEMENT_REPOSITORY, "save_editable") as save,
        ):
            self.assertTrue(editor.save_placements())
        save.assert_called_once_with(editor.placements)
        self.assertEqual(editor.load_problems, [])

    def test_save_placements_without_problems_does_not_ask(self):
        editor = self.make_saving_editor([])
        with (
            mock.patch.object(object_editor.messagebox, "askyesno") as ask,
            mock.patch.object(object_editor.PLACEMENT_REPOSITORY, "save_editable") as save,
        ):
            self.assertTrue(editor.save_placements())
        ask.assert_not_called()
        save.assert_called_once()

    def make_key_editor(self) -> Any:
        """道具切替だけを試す。Tk窓は作らず、変数の代わりに記録用の部品を置く。"""

        class Recorder:
            def __init__(self) -> None:
                self.value: object = None

            def set(self, value: object) -> None:
                self.value = value

        editor: Any = ObjectEditor.__new__(ObjectEditor)
        editor.tool_var = Recorder()
        editor.status_var = Recorder()
        return editor

    def test_tool_keys_switch_tools_regardless_of_case(self):
        editor = self.make_key_editor()
        for keysym, tool in (("p", "pencil"), ("E", "eraser"), ("i", "eyedropper"), ("F", "fill")):
            with self.subTest(keysym=keysym):
                editor.select_tool_by_key(SimpleNamespace(keysym=keysym, state=0))
                self.assertEqual(editor.tool_var.value, tool)
        self.assertIn("塗りつぶし", editor.status_var.value)

    def test_unknown_or_ctrl_keys_keep_the_current_tool(self):
        editor = self.make_key_editor()
        editor.tool_var.set("fill")
        editor.select_tool_by_key(SimpleNamespace(keysym="x", state=0))
        editor.select_tool_by_key(
            SimpleNamespace(keysym="e", state=object_editor.CONTROL_KEY_STATE)
        )
        self.assertEqual(editor.tool_var.value, "fill")

    def test_ctrl_z_runs_undo_and_stops_default_handling(self):
        editor = self.make_editor([[None]])
        with mock.patch.object(editor, "undo") as undo:
            result = editor.undo_shortcut()
        undo.assert_called_once_with()
        self.assertEqual(result, "break")

    def test_ctrl_z_in_a_text_field_leaves_the_canvas_alone(self):
        editor: Any = self.make_editor([[None]])
        for widget_class in ("TEntry", "Text", "TCombobox", "TSpinbox"):
            with self.subTest(widget_class=widget_class), mock.patch.object(editor, "undo") as undo:
                event = SimpleNamespace(
                    widget=SimpleNamespace(winfo_class=lambda c=widget_class: c)
                )
                result = editor.undo_shortcut(event)
            undo.assert_not_called()
            self.assertIsNone(result)

    def test_undo_ends_the_stroke_so_a_later_drag_does_not_paint(self):
        editor: Any = self.make_editor([[None]])
        editor.undo_stack = [[[None]]]
        editor.redo_stack = []
        editor.painting = True
        editor.last_cell = (0, 0)
        event = SimpleNamespace(x=0, y=0)
        with (
            mock.patch.object(editor, "redraw_editor"),
            mock.patch.object(editor, "redraw_preview"),
            mock.patch.object(editor, "paint_event") as paint,
        ):
            editor.undo()
            self.assertFalse(editor.painting)
            self.assertIsNone(editor.last_cell)
            editor.continue_paint(event)
            editor.continue_erase(event)
        paint.assert_not_called()

    def test_ctrl_z_on_the_canvas_still_undoes(self):
        editor: Any = self.make_editor([[None]])
        event = SimpleNamespace(widget=SimpleNamespace(winfo_class=lambda: "Canvas"))
        with mock.patch.object(editor, "undo") as undo:
            result = editor.undo_shortcut(event)
        undo.assert_called_once_with()
        self.assertEqual(result, "break")

    # {"責務": "やり直しの履歴操作（取り消し・やり直し・新しい描画による履歴の破棄）を試験用の編集窓なしで確かめる補助",
    #  "処理": "redo_stack と描画・プレビュー再描画を空の部品に置き換えた ObjectEditor を作る",
    #  "引数": ["pixels: 初期の画素"],
    #  "戻り値": ["ObjectEditor 相当のテスト用オブジェクト"]}
    def make_history_editor(self, pixels: list[list[str | None]]) -> Any:
        editor: Any = self.make_editor(pixels)
        editor.undo_stack = []
        editor.redo_stack = []
        editor.painting = False
        editor.last_cell = None
        return editor

    def test_redo_restores_what_undo_removed(self):
        editor = self.make_history_editor([[None]])
        with (
            mock.patch.object(editor, "redraw_editor"),
            mock.patch.object(editor, "redraw_preview"),
        ):
            editor.snapshot()
            editor.pixels = [["#ff0000"]]
            editor.undo()
            self.assertEqual(editor.pixels, [[None]])
            editor.redo()
        self.assertEqual(editor.pixels, [["#ff0000"]])
        self.assertEqual(editor.redo_stack, [])

    def test_a_new_change_after_undo_discards_redo_history(self):
        editor = self.make_history_editor([[None]])
        with (
            mock.patch.object(editor, "redraw_editor"),
            mock.patch.object(editor, "redraw_preview"),
        ):
            editor.snapshot()
            editor.pixels = [["#ff0000"]]
            editor.undo()
            editor.snapshot()  # 新しい描画や変形に当たる操作
            editor.pixels = [["#00ff00"]]
            editor.redo()
        self.assertEqual(editor.pixels, [["#00ff00"]])
        self.assertEqual(editor.undo_stack, [[[None]]])

    def test_redo_with_empty_history_does_nothing(self):
        editor = self.make_history_editor([["#ff0000"]])
        with mock.patch.object(editor, "redraw_editor") as redraw:
            editor.redo()
        redraw.assert_not_called()
        self.assertEqual(editor.pixels, [["#ff0000"]])

    def test_redo_ends_the_stroke_so_a_later_drag_does_not_paint(self):
        editor = self.make_history_editor([[None]])
        editor.redo_stack = [[["#ff0000"]]]
        editor.painting = True
        editor.last_cell = (0, 0)
        event = SimpleNamespace(x=0, y=0)
        with (
            mock.patch.object(editor, "redraw_editor"),
            mock.patch.object(editor, "redraw_preview"),
            mock.patch.object(editor, "paint_event") as paint,
        ):
            editor.redo()
            self.assertFalse(editor.painting)
            self.assertIsNone(editor.last_cell)
            editor.continue_paint(event)
            editor.continue_erase(event)
        paint.assert_not_called()

    def test_redo_shortcut_runs_redo_and_stops_default_handling(self):
        editor: Any = self.make_editor([[None]])
        with mock.patch.object(editor, "redo") as redo:
            result = editor.redo_shortcut()
        redo.assert_called_once_with()
        self.assertEqual(result, "break")

    def test_redo_shortcut_in_a_text_field_leaves_the_canvas_alone(self):
        editor: Any = self.make_editor([[None]])
        for widget_class in ("Entry", "Text", "TCombobox", "TSpinbox"):
            with self.subTest(widget_class=widget_class), mock.patch.object(editor, "redo") as redo:
                event = SimpleNamespace(
                    widget=SimpleNamespace(winfo_class=lambda c=widget_class: c)
                )
                result = editor.redo_shortcut(event)
            redo.assert_not_called()
            self.assertIsNone(result)

    def test_loading_a_source_clears_redo_history(self):
        class Recorder:
            def __init__(self, value: object = None) -> None:
                self.value = value

            def get(self) -> object:
                return self.value

            def set(self, value: object) -> None:
                self.value = value

        editor = self.make_history_editor([[None]])
        editor.redo_stack = [[["#ff0000"]]]
        editor.size_var = Recorder(1)
        editor.zoom_var = Recorder(100)
        loaded = [["#00ff00"]]
        with (
            mock.patch.object(
                object_editor.PIXEL_OBJECT_REPOSITORY, "load", return_value=(1, loaded)
            ),
            mock.patch.object(editor, "redraw_editor"),
        ):
            editor.load_source({"source": "objects/dummy.png"})
        self.assertEqual(editor.redo_stack, [])
        self.assertEqual(editor.pixels, loaded)


if __name__ == "__main__":
    unittest.main()
