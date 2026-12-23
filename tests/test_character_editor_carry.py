"""キャラクターエディターが物の持ち方を保持・変更できることを確認する。"""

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


# {"責務": "持ち方の読込・変更・画面内の収まりを検証する", "フィールド": {"root": "非表示のTkウィンドウ"}}
class CharacterEditorCarryTests(unittest.TestCase):
    # {"責務": "非表示ウィンドウにエディターを作る", "処理": "Tkがない環境はskipする",
    #  "引数": [], "戻り値": []}
    def setUp(self) -> None:
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"Tk is unavailable: {exc}")
        self.addCleanup(self.root.destroy)
        self.root.withdraw()
        self.editor = character_editor.CharacterEditor(self.root)

    # {"責務": "指定IDのキャラクターを選ぶ", "処理": "一覧の選択を切り替える",
    #  "引数": ["キャラクターID"], "戻り値": []}
    def select(self, character_id: str) -> None:
        index = [item.id for item in self.editor.definitions].index(character_id)
        self.editor.character_list.selection_clear(0, "end")
        self.editor.character_list.selection_set(index)
        self.editor._select_character()

    # {"責務": "持ち方が選択に追従し、反映しても失われないことを確認する",
    #  "処理": "2匹の表示を確認し、まるを手持ちへ変える", "引数": [], "戻り値": []}
    def test_carry_style_is_shown_and_applied(self) -> None:
        self.select("kadoka")
        self.assertEqual(self.editor.carry_style_var.get(), "手で持つ")
        self.select("maru")
        self.assertEqual(self.editor.carry_style_var.get(), "口でくわえる")
        self.assertEqual(self.editor._definition_from_fields().carry_style, "mouth")
        self.editor.carry_style_var.set("手で持つ")
        self.assertEqual(self.editor._definition_from_fields().carry_style, "hands")

    # {"責務": "最小サイズでも保存ボタンまで収まることを確認する",
    #  "処理": "必要な大きさを最小サイズと比べる", "引数": [], "戻り値": []}
    def test_form_fits_the_minimum_window(self) -> None:
        with mock.patch.object(character_editor, "messagebox"):
            self.root.update_idletasks()
        width, height = self.root.minsize()
        self.assertLessEqual(self.root.winfo_reqheight(), height)
        self.assertLessEqual(self.root.winfo_reqwidth(), width)


if __name__ == "__main__":
    unittest.main()
