"""同梱の日本語フォントが、表示される文字を全て持つことを確かめる。

OS に日本語フォントが無くても台詞が「□」にならないように、配布する JSON と
GDScript の文字列に使われる文字が、同梱 TTF の cmap に全て含まれることを検査する。
TTF の読み取りは標準ライブラリだけで行う（Godot を起動しない）。
"""

from __future__ import annotations

import bisect
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests.godot_support import find_test_godot

ROOT = Path(__file__).resolve().parents[1]
FONT = ROOT / "godot" / "fonts" / "BIZUDPGothic-Regular.ttf"
OFL = ROOT / "godot" / "fonts" / "OFL.txt"
MANIFEST = ROOT / "tools" / "release" / "release_manifest.json"
UI_FONT = ROOT / "godot" / "scripts" / "ui_font.gd"
VIEWS = (
    ROOT / "godot" / "scripts" / "bubble_view.gd",
    ROOT / "godot" / "scripts" / "name_view.gd",
    ROOT / "godot" / "scripts" / "notice_view.gd",
)
GODOT_SCRIPTS = ROOT / "godot" / "scripts"
# docs/同梱素材の出所とライセンス確認.md に記録した値。フォントを差し替えたら両方を直す。
FONT_SHA256 = "258d7156c165f2ff774b6efee637c22c3b950de0d8a10e501137061bc8085d01"
STRING_LITERAL = re.compile(r'"((?:[^"\\\n]|\\.)*)"')


# {
#   "責務": {"read_cmap": "TTF の cmap から、文字コードが字形を持つかを判定する関数を作る"},
#   "処理": ["(3,10) の format 12 を優先し、無ければ (3,1) の format 4 を読む", "glyph 0 は字形が無いものとして扱う"],
#   "引数": {"data": "TTF ファイルの中身（bytes）"},
#   "戻り値": "文字コード（int）を受けて字形の有無（bool）を返す関数"
# }
def read_cmap(data: bytes):
    num_tables = struct.unpack_from(">H", data, 4)[0]
    cmap_offset = None
    for index in range(num_tables):
        tag, _checksum, offset, _length = struct.unpack_from(">4sIII", data, 12 + 16 * index)
        if tag == b"cmap":
            cmap_offset = offset
    if cmap_offset is None:
        raise ValueError("cmap テーブルがありません")
    count = struct.unpack_from(">H", data, cmap_offset + 2)[0]
    subtables = {}
    for index in range(count):
        platform, encoding, offset = struct.unpack_from(">HHI", data, cmap_offset + 4 + 8 * index)
        subtables[(platform, encoding)] = cmap_offset + offset
    if (3, 10) in subtables and struct.unpack_from(">H", data, subtables[(3, 10)])[0] == 12:
        return _format12(data, subtables[(3, 10)])
    if (3, 1) in subtables and struct.unpack_from(">H", data, subtables[(3, 1)])[0] == 4:
        return _format4(data, subtables[(3, 1)])
    raise ValueError("対応する cmap（format 12 / 4）がありません")


# {
#   "責務": {"_format12": "cmap format 12（文字コードの区間表）を判定関数にする"},
#   "処理": ["区間の開始と終了を読み、二分探索で含まれるかを調べる"],
#   "引数": {"data": "TTF の中身", "offset": "format 12 subtable の位置"},
#   "戻り値": "文字コードが字形を持つかを返す関数"
# }
def _format12(data: bytes, offset: int):
    groups = struct.unpack_from(">I", data, offset + 12)[0]
    starts: list[int] = []
    ends: list[int] = []
    for index in range(groups):
        start, end, _glyph = struct.unpack_from(">III", data, offset + 16 + 12 * index)
        starts.append(start)
        ends.append(end)

    def has(code: int) -> bool:
        position = bisect.bisect_right(starts, code) - 1
        return position >= 0 and code <= ends[position]

    return has


# {
#   "責務": {"_format4": "cmap format 4（BMP の区間表と idRangeOffset）を判定関数にする"},
#   "処理": ["区間ごとの終了コードを二分探索し、idRangeOffset の有無で glyph を求める", "glyph が 0 なら字形なし"],
#   "引数": {"data": "TTF の中身", "offset": "format 4 subtable の位置"},
#   "戻り値": "文字コードが字形を持つかを返す関数"
# }
def _format4(data: bytes, offset: int):
    segments = struct.unpack_from(">H", data, offset + 6)[0] // 2
    end_base = offset + 14
    start_base = end_base + 2 * segments + 2
    delta_base = start_base + 2 * segments
    range_base = delta_base + 2 * segments
    ends = list(struct.unpack_from(f">{segments}H", data, end_base))

    def has(code: int) -> bool:
        if code > 0xFFFF:
            return False
        index = bisect.bisect_left(ends, code)
        if index >= segments:
            return False
        start = struct.unpack_from(">H", data, start_base + 2 * index)[0]
        if code < start:
            return False
        delta = struct.unpack_from(">h", data, delta_base + 2 * index)[0]
        range_offset = struct.unpack_from(">H", data, range_base + 2 * index)[0]
        if range_offset == 0:
            glyph = (code + delta) & 0xFFFF
        else:
            address = range_base + 2 * index + range_offset + 2 * (code - start)
            glyph = struct.unpack_from(">H", data, address)[0]
            if glyph:
                glyph = (glyph + delta) & 0xFFFF
        return glyph != 0

    return has


# {
#   "責務": {"json_strings": "JSON の値から全ての文字列を再帰で集める"},
#   "処理": ["辞書のキーと値、配列の要素を順に調べ、文字列だけを返す"],
#   "引数": {"value": "JSON を読んだ値"},
#   "戻り値": "文字列のリスト"
# }
def json_strings(value) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        found: list[str] = []
        for key, item in value.items():
            found.extend(json_strings(key))
            found.extend(json_strings(item))
        return found
    if isinstance(value, list):
        found = []
        for item in value:
            found.extend(json_strings(item))
        return found
    return []


# {
#   "責務": {"shipped_json_files": "配布する JSON の一覧を作る"},
#   "処理": ["manifest の godot_linux.include を読み、ファイルと、ディレクトリの中の .json を集める"],
#   "引数": {},
#   "戻り値": "配布する JSON ファイルのパスのリスト"
# }
def shipped_json_files() -> list[Path]:
    include = json.loads(MANIFEST.read_text(encoding="utf-8"))["godot_linux"]["include"]
    files: list[Path] = []
    for entry in include:
        path = ROOT / entry
        if path.is_file() and path.suffix == ".json":
            files.append(path)
        elif path.is_dir():
            files.extend(sorted(path.rglob("*.json")))
    return files


# {
#   "責務": {"displayed_text": "画面に出る可能性のある文字列を全て集める"},
#   "処理": ["配布する JSON の文字列値を集める", "GDScript の文字列リテラルを集める（行頭が # のコメントは除く）"],
#   "引数": {},
#   "戻り値": "文字列のリスト"
# }
def displayed_text() -> list[str]:
    texts: list[str] = []
    for path in shipped_json_files():
        texts.extend(json_strings(json.loads(path.read_text(encoding="utf-8"))))
    for path in sorted(GODOT_SCRIPTS.glob("*.gd")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.lstrip().startswith("#"):
                continue
            texts.extend(match.group(1) for match in STRING_LITERAL.finditer(line))
    return texts


# {
#   "責務": {"missing_characters": "文字列のうち、字形が無い文字を重複なく集める"},
#   "処理": ["制御文字と改行を除き、has が False の文字を順序どおりに返す"],
#   "引数": {"texts": "調べる文字列のリスト", "has": "字形の有無を返す関数"},
#   "戻り値": "字形が無い文字のリスト"
# }
def missing_characters(texts: list[str], has) -> list[str]:
    missing: list[str] = []
    for text in texts:
        for character in text:
            if character.isspace() or ord(character) < 0x20:
                continue
            if not has(ord(character)) and character not in missing:
                missing.append(character)
    return missing


class BundledFontTests(unittest.TestCase):
    # {
    #   "責務": {"test_font_and_license_are_the_recorded_files": "同梱フォントと OFL 本文が記録どおりの実体であることを検査する"},
    #   "処理": ["TTF の SHA256 を記録値と比べる", "OFL.txt が存在し、OFL の本文であることを確かめる"],
    #   "引数": {},
    #   "戻り値": []
    # }
    def test_font_and_license_are_the_recorded_files(self) -> None:
        self.assertEqual(hashlib.sha256(FONT.read_bytes()).hexdigest(), FONT_SHA256)
        license_text = OFL.read_text(encoding="utf-8")
        self.assertIn("SIL OPEN FONT LICENSE Version 1.1", license_text)

    # {
    #   "責務": {"test_font_import_is_committed": "Godot の取り込み設定を配布対象として持つことを検査する"},
    #   "処理": ["TTF の .import と、ui_font.gd の .uid がある", "import の type が FontFile である"],
    #   "引数": {},
    #   "戻り値": []
    # }
    def test_font_import_is_committed(self) -> None:
        import_file = FONT.with_name(FONT.name + ".import")
        self.assertTrue(import_file.is_file())
        self.assertIn('importer="keep"', import_file.read_text(encoding="utf-8"))
        self.assertTrue(UI_FONT.with_name(UI_FONT.name + ".uid").is_file())

    # {
    #   "責務": {"test_views_use_the_shared_font_entry": "吹き出しと名前が共通の入口を使い、SystemFont を直接作らないことを検査する"},
    #   "処理": ["2つの view が ui_font.gd を preload し、get_font() を使う", "view 側で SystemFont を作らない"],
    #   "引数": {},
    #   "戻り値": []
    # }
    def test_views_use_the_shared_font_entry(self) -> None:
        for path in VIEWS:
            text = path.read_text(encoding="utf-8")
            self.assertIn('preload("res://scripts/ui_font.gd")', text, path.name)
            self.assertIn("UiFont.get_font()", text, path.name)
            self.assertNotIn("SystemFont.new()", text, path.name)

    # {
    #   "責務": {"test_ui_font_keeps_bundled_font_first_and_system_fallbacks": "同梱を主、OS の3書体を予備にすることを検査する"},
    #   "処理": ["ui_font.gd が同梱 TTF を preload し、fallbacks に SystemFont の3書体名を置く"],
    #   "引数": {},
    #   "戻り値": []
    # }
    def test_ui_font_keeps_bundled_font_first_and_system_fallbacks(self) -> None:
        text = UI_FONT.read_text(encoding="utf-8")
        self.assertIn('BUNDLED_PATH := "res://fonts/BIZUDPGothic-Regular.ttf"', text)
        self.assertIn("FileAccess.get_file_as_bytes(BUNDLED_PATH)", text)
        self.assertNotIn('preload("res://fonts/', text)
        for name in ("Yu Gothic", "Meiryo", "Noto Sans CJK JP"):
            self.assertIn(f'"{name}"', text)

    # {
    #   "責務": {"test_manifest_ships_the_license_in_the_zip": "配布 zip に OFL 本文が入る設定を検査する"},
    #   "処理": ["Linux と Windows の include が godot/fonts/OFL.txt を含む"],
    #   "引数": {},
    #   "戻り値": []
    # }
    def test_manifest_ships_the_license_in_the_zip(self) -> None:
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        for key in ("godot_linux", "godot_windows"):
            self.assertIn("godot/fonts/OFL.txt", manifest[key]["include"], key)

    # {
    #   "責務": {"test_every_displayed_character_is_in_the_bundled_font": "表示される文字が全て同梱フォントにあることを検査する"},
    #   "処理": ["配布 JSON と GDScript の文字列を集める", "字形の無い文字を集め、1つも無いことを確かめる"],
    #   "引数": {},
    #   "戻り値": []
    # }
    def test_every_displayed_character_is_in_the_bundled_font(self) -> None:
        has = read_cmap(FONT.read_bytes())
        missing = missing_characters(displayed_text(), has)
        self.assertEqual(missing, [], "同梱フォントに無い文字: " + "".join(missing))

    # {
    #   "責務": {"test_bundled_font_loads_without_dot_godot": ".godot/ の無い写しで、同梱フォントが Godot から読めることを確かめる"},
    #   "処理": ["godot/ を .godot 抜きで一時フォルダーへコピーする", "headless の Godot で tests/test_bundled_font.gd を実行し、終了コード0と SCRIPT ERROR の無さを確かめる"],
    #   "引数": {},
    #   "戻り値": []
    # }
    @unittest.skipUnless(find_test_godot() is not None, "Godot が無いため skip")
    def test_bundled_font_loads_without_dot_godot(self) -> None:
        godot = find_test_godot()
        assert godot is not None
        with tempfile.TemporaryDirectory(
            dir=os.environ.get("OBAKE_SCRATCH_DIR") or None
        ) as directory:
            copy = Path(directory) / "godot"
            shutil.copytree(ROOT / "godot", copy, ignore=shutil.ignore_patterns(".godot"))
            self.assertFalse((copy / ".godot").exists())
            result = subprocess.run(
                [
                    str(godot),
                    "--headless",
                    "--path",
                    str(copy),
                    "--script",
                    "res://tests/test_bundled_font.gd",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=300,
                check=False,
            )
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, 0, output[-2000:])
        self.assertIn("BUNDLED_FONT FontFile ok=true", output)
        self.assertNotIn("SCRIPT ERROR", output)
        self.assertNotIn("ERROR:", output)

    # {
    #   "責務": {"test_checker_reports_characters_the_font_lacks": "検査が、無い文字を実際に見つけることを確かめる"},
    #   "処理": ["同梱フォントにある「お」は報告されず、字形の無い絵文字は報告されることを確かめる"],
    #   "引数": {},
    #   "戻り値": []
    # }
    def test_checker_reports_characters_the_font_lacks(self) -> None:
        has = read_cmap(FONT.read_bytes())
        self.assertTrue(has(ord("お")))
        self.assertEqual(missing_characters(["お"], has), [])
        self.assertEqual(missing_characters(["お\U0001f47b"], has), ["\U0001f47b"])

    # {
    #   "責務": {"test_screenshot_workflow_uses_only_the_bundled_font": "撮影 CI が OS の日本語フォントを入れず、入っていれば失敗することを検査する"},
    #   "処理": ["screenshots.yml に fonts-noto-cjk の導入が無いことを確かめる", "fc-list :lang=ja の結果で失敗させる手順があることを確かめる"],
    #   "引数": {},
    #   "戻り値": []
    # }
    def test_screenshot_workflow_uses_only_the_bundled_font(self) -> None:
        workflow = (ROOT / ".github" / "workflows" / "screenshots.yml").read_text(encoding="utf-8")
        self.assertNotIn("fonts-noto-cjk", workflow)
        self.assertNotIn("Noto Sans CJK JP", workflow)
        self.assertIn("fc-list :lang=ja", workflow)
        self.assertIn("fontconfig", workflow)
        self.assertIn("command -v fc-list", workflow)
        self.assertIn("exit 1", workflow)

    # {
    #   "責務": {"test_checker_fails_when_a_shipped_string_is_missing": "字形の無い文字を含む文字列で検査が失敗することを確かめる"},
    #   "処理": ["実際の字形表に無い文字（絵文字）を含む文字列を与え、missing_characters が非空になることを確かめる"],
    #   "引数": {},
    #   "戻り値": []
    # }
    def test_checker_fails_when_a_shipped_string_is_missing(self) -> None:
        has = read_cmap(FONT.read_bytes())
        self.assertNotEqual(missing_characters(["台詞\U0001f47b"], has), [])


if __name__ == "__main__":
    unittest.main()
