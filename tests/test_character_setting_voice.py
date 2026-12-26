import json
import sys
import unittest
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_DIR))

# 設定（GitHub issue #10）: かどかの一人称は「僕」だけ。まるの一人称は「まる」で、「僕」は使わない。
KADOKA_FIRST_PERSON = "僕"
# 他の一人称は、両キャラクターとも使ってはいけない（設定にない一人称の混入を検出する）。
FORBIDDEN_FIRST_PERSON = ("私", "わたし", "あたし", "俺", "おれ", "ぼく", "ボク", "わし")
# 設定「人を『にんげん』と呼ぶ」。人間という漢字の呼び方を発話に出さない。
FORBIDDEN_HUMAN_ADDRESS = ("人間",)
# かどかの発話は短い。上限は現データのかどか最長（15字）を根拠にし、短さの回帰を検出する。
KADOKA_MAX_CHARS = 15


def load_say_lines() -> list[tuple[str, str]]:
    # 処理: conversations.json の say 行を (話者, 発話) の組で集める。
    # 引数: なし。
    # 戻り値: list[tuple[str, str]] - 話者ID（kadoka/maru）と発話文。
    data = json.loads((PROJECT_DIR / "conversations.json").read_text(encoding="utf-8"))
    return [
        (step["speaker"], step["text"])
        for conversation in data
        for step in conversation.get("steps", [])
        if step.get("type") == "say"
    ]


class CharacterSettingVoiceTests(unittest.TestCase):
    # {"責務": "キャラクター設定（一人称・人の呼び方・発話の短さ）に会話データが沿うことを確かめる", "フィールド": "なし（テストメソッドのみ）"}

    def test_first_person_of_each_character_matches_setting(self):
        # 処理: 話者ごとに禁止一人称が含まれないことを検査し、かどかの「僕」は許可する。
        # 引数: なし。
        # 戻り値: なし。
        for speaker, text in load_say_lines():
            for word in FORBIDDEN_FIRST_PERSON:
                self.assertNotIn(word, text, f"{speaker}: {text}")
            if speaker == "maru":
                self.assertNotIn(KADOKA_FIRST_PERSON, text, text)

    def test_kadoka_uses_boku_as_first_person_somewhere(self):
        # 処理: かどかの発話に一人称「僕」が1回以上あることを確かめ、設定の反映を検出する。
        # 引数: なし。
        # 戻り値: なし。
        lines = [text for speaker, text in load_say_lines() if speaker == "kadoka"]
        self.assertTrue(any(KADOKA_FIRST_PERSON in text for text in lines))

    def test_humans_are_called_nin_gen(self):
        # 処理: 人間の呼び方に漢字の「人間」を使わず、「にんげん」が1回以上出ることを確かめる。
        # 引数: なし。
        # 戻り値: なし。
        lines = [text for _speaker, text in load_say_lines()]
        for text in lines:
            for word in FORBIDDEN_HUMAN_ADDRESS:
                self.assertNotIn(word, text, text)
        self.assertTrue(any("にんげん" in text for text in lines))

    def test_kadoka_lines_stay_short(self):
        # 処理: かどかの各発話が KADOKA_MAX_CHARS 字以下であることを確かめる。
        # 引数: なし。
        # 戻り値: なし。
        for speaker, text in load_say_lines():
            if speaker == "kadoka":
                self.assertLessEqual(len(text), KADOKA_MAX_CHARS, text)

    def test_speaker_ids_are_known(self):
        # 処理: 話者IDが設定済みの2キャラクター以外にないことを確かめ、誤った話者の混入を検出する。
        # 引数: なし。
        # 戻り値: なし。
        speakers = {speaker for speaker, _text in load_say_lines()}
        self.assertTrue(speakers <= {"kadoka", "maru"}, speakers)


if __name__ == "__main__":
    unittest.main()
