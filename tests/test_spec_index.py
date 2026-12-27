"""仕様索引の生成（tools/spec/generate_spec_index.py）の収集・壊れたJSON・--check を一時ソースで確かめる。"""

from __future__ import annotations

import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from tools.spec.generate_spec_index import build_index, main

# 実行されると失敗するimportを含める。生成はコードを import しないので成功しなければならない
SAMPLE = """
import definitely_missing_module_for_spec_test

# {"責務": "保存済みの値を読み取る", "処理": ["値をそのまま返す"], "引数": {"value": "値"}, "戻り値": {"result": "読んだ値"}}
def read_value(value: object) -> object:
    return value


# {"責務": "値を保持する", "フィールド": {"items": "保持する一覧"}}
class Store:
    # {"責務": "値を1件追加する", "処理": ["一覧へ追加する"], "引数": {"item": "追加する値"}, "戻り値": []}
    def put(self, item: object) -> None:
        self.items = item

    def _hidden(self) -> None:
        pass


# {"責務": "壊れたJSONの例", "処理": [}
def broken() -> None:
    pass


def plain() -> None:
    pass
"""


def write_sample(root: Path) -> None:
    engine = root / "engine"
    engine.mkdir(parents=True)
    (engine / "__init__.py").write_text("", encoding="utf-8")
    (engine / "sample.py").write_text(SAMPLE, encoding="utf-8")


class SpecIndexTests(unittest.TestCase):
    def test_collects_classes_then_functions_in_source_order(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_sample(root)
            text = build_index(root, "engine")

        store = text.index("### `engine.sample.Store`")
        put = text.index("### `engine.sample.Store.put`")
        read = text.index("### `engine.sample.read_value`")
        self.assertLess(store, put)
        self.assertLess(put, read)
        self.assertIn("- 責務: 値を1件追加する", text)
        self.assertIn("- シグネチャ: `def read_value(value: object) -> object`", text)
        self.assertIn("- シグネチャ: `class Store`", text)

    def test_private_names_are_not_listed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_sample(root)
            text = build_index(root, "engine")

        self.assertNotIn("_hidden", text)
        self.assertNotIn("__init__", text)

    def test_broken_and_missing_comments_are_listed_at_end(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_sample(root)
            text = build_index(root, "engine")

        missing = text.index("## コメントが無い・JSONが壊れている公開宣言")
        self.assertLess(text.index("### `engine.sample.read_value`"), missing)
        tail = text[missing:]
        self.assertIn("`engine.sample.broken`", tail)
        self.assertIn("JSONが壊れている", tail)
        self.assertIn("`engine.sample.plain`", tail)
        self.assertIn("コメントが無い", tail)
        self.assertNotIn("`engine.sample.broken`", text[:missing])

    def test_output_is_deterministic(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_sample(root)
            first = build_index(root, "engine")
            second = build_index(root, "engine")

        self.assertEqual(first, second)
        self.assertTrue(first.endswith("\n"))
        self.assertNotIn("\r", first)

    def test_check_fails_when_output_is_missing_or_stale(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_sample(root)
            output = root / "docs" / "spec_index" / "engine.md"
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(main(["--root", str(root), "--check"]), 1)
                self.assertEqual(main(["--root", str(root)]), 0)
                self.assertEqual(main(["--root", str(root), "--check"]), 0)
                output.write_bytes(b"stale\n")
                self.assertEqual(main(["--root", str(root), "--check"]), 1)

    def test_check_accepts_crlf_checkout(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_sample(root)
            with contextlib.redirect_stderr(io.StringIO()):
                main(["--root", str(root)])
            output = root / "docs" / "spec_index" / "engine.md"
            crlf = output.read_bytes().replace(b"\n", b"\r\n")
            output.write_bytes(crlf)
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(main(["--root", str(root), "--check"]), 0)


LOOSE_SAMPLE = """
# {
#   責務: [
#     start: 1行目の責務
#     2行目の説明
#   ]
#   処理: [
#     1: 最初の処理
#   ]
#   戻り値: [
#     result: 結果
#   ]
# }
def start(value: int) -> int:
    return value


# {
#   責務: [
#     broken: 閉じ括弧の無い項目
# }
def loose_broken() -> None:
    pass
"""


class LooseFormatTests(unittest.TestCase):
    def test_reads_unquoted_loose_format_and_shows_first_line_of_responsibility(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            engine = root / "engine"
            engine.mkdir(parents=True)
            (engine / "loose.py").write_text(LOOSE_SAMPLE, encoding="utf-8")
            text = build_index(root, "engine")

        self.assertIn("- 責務: start: 1行目の責務", text)
        self.assertNotIn("2行目の説明", text)
        self.assertIn("  - 1: 最初の処理", text)
        self.assertIn("- 戻り値:\n  - result: 結果", text)
        missing = text[text.index("## コメントが無い") :]
        self.assertIn("`engine.loose.loose_broken`", missing)
        self.assertIn("書式が壊れている", missing)
        self.assertNotIn("`engine.loose.start`", missing)


QUOTED_KEY_SAMPLE = """
# {
#   "責務": "引用符つきのキー"
#   "処理": "カンマ抜けの壊れたJSON"
# }
def quoted_key() -> None:
    pass


# {
#   a|b 縦線を含む行
# }
def pipe_error() -> None:
    pass
"""


class RegressionTests(unittest.TestCase):
    def test_quoted_keys_in_loose_form_are_reported_as_broken_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            engine = root / "engine"
            engine.mkdir(parents=True)
            (engine / "quoted.py").write_text(QUOTED_KEY_SAMPLE, encoding="utf-8")
            text = build_index(root, "engine")

        missing = text[text.index("## コメントが無い") :]
        self.assertIn("`engine.quoted.quoted_key`", missing)
        self.assertIn("JSONが壊れている", missing)
        self.assertNotIn("`engine.quoted.quoted_key`", text[: text.index("## コメントが無い")])

    def test_pipe_in_status_cell_is_escaped(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            engine = root / "engine"
            engine.mkdir(parents=True)
            (engine / "quoted.py").write_text(QUOTED_KEY_SAMPLE, encoding="utf-8")
            text = build_index(root, "engine")

        row = next(line for line in text.splitlines() if "`engine.quoted.pipe_error`" in line)
        self.assertIn("項目の形が分からない: a\\|b 縦線を含む行", row)
        self.assertEqual(row.count("|") - row.count("\\|"), 4)


if __name__ == "__main__":
    unittest.main()
