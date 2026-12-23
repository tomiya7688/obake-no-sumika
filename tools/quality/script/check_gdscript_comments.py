"""GDScript の JSON-like コメントを検査する（Issue #64）。

godot/ 配下の .gd で、class_name・内部 class・func の直前にある JSON-like コメントの
必須キー、引数名、フィールド名、重複、未完成を機械的に確認する。意味の正しさは検査しない。
既定は報告のみ（終了コード0）。--base を渡すと、差分が触れた宣言の違反だけを失敗にする。
--strict は違反が1件でもあれば失敗にする。
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

# {
#   "責務": {"PROJECT_ROOT": "このファイルから見た作業ツリーの位置を定数で持つ"},
#   "補足": ["tools/quality/script から3つ上がリポジトリルート"]
# }
PROJECT_ROOT = Path(__file__).resolve().parents[3]
SOURCE_DIR = "godot"
TEST_DIR_NAME = "tests"
SKIPPED_DIR_NAMES = frozenset({".godot", "addons"})
DEFAULT_LIMIT = 30

# 正本 Json-like-comment-outs の SPECIFICATION.md の日本語キーと英語別名の対応。
SEMANTIC_KEYS = {
    "責務": "Responsibility",
    "処理": "Action",
    "フィールド": "Fields",
    "引数": "Param",
    "戻り値": "Returns",
    "副作用": "SideEffect",
    "エラー": "Error",
    "補足": "Note",
}
ALIAS_TO_JAPANESE = {
    **{english: japanese for japanese, english in SEMANTIC_KEYS.items()},
    **{japanese: japanese for japanese in SEMANTIC_KEYS},
}
# #58 の適用基準。クラスは責務とフィールド、関数・メソッドは責務・処理・引数・戻り値が必須。
REQUIRED_KEYS = {
    "class": ("責務", "フィールド"),
    "func": ("責務", "処理", "引数", "戻り値"),
}
# void 相当の関数は引数・戻り値が空でもよい（#58）。
MAY_BE_EMPTY = frozenset({"引数", "戻り値"})
# 暫定の除外（#58 の除外基準が確定するまで）。Godot の定型コールバックだけを除外する。
CALLBACK_NAMES = frozenset(
    {
        "_ready",
        "_enter_tree",
        "_exit_tree",
        "_process",
        "_physics_process",
        "_input",
        "_unhandled_input",
        "_unhandled_key_input",
        "_gui_input",
        "_draw",
        "_notification",
        "_to_string",
    }
)
# 形式エラー以外の分類。error は失敗候補、warning は報告のみ。
ERROR_CATEGORIES = frozenset(
    {
        "missing_comment",
        "format",
        "missing_key",
        "duplicate_key",
        "arg_mismatch",
        "field_mismatch",
    }
)

ANNOTATION = re.compile(r"^\s*@\w+")
CLASS_NAME = re.compile(r"^class_name\s+(?P<name>\w+)")
INNER_CLASS = re.compile(r"^\s*class\s+(?P<name>\w+)(?:\s+extends\s+[\w.]+)?\s*:\s*$")
FUNC = re.compile(r"^(\s*)(?:static\s+)?func\s+(\w+)\s*\(")
VAR = re.compile(r"^\s*(?:@\w+(?:\([^)]*\))?\s+)*(?:static\s+)?var\s+(\w+)")
PARAM = re.compile(r"^\s*(?:\.\.\.)?\s*([A-Za-z_]\w*)")
JSON_START = re.compile(r'\{\s*"')
BLOCK_HEADER = re.compile(r"^([^\s:\[\]]+):\s*\[$")
BLOCK_EMPTY = re.compile(r"^([^\s:\[\]]+):\s*\[\]$")
BLOCK_ENTRY = re.compile(r"^([^:]+):\s*(.*)$")
HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")


# {
#   "責務": {"CheckError": "検査を実行できない時の失敗を表す（終了コード2）"},
#   "フィールド": {}
# }
class CheckError(Exception):
    """検査を実行できない（設定・入出力・git の失敗）。終了コード2になる。"""


# {
#   "責務": {"DuplicateKeyError": "JSON オブジェクト内の重複キーを表す"},
#   "フィールド": {}
# }
class DuplicateKeyError(ValueError):
    """JSON オブジェクト内の同じキーを表す。"""


# {
#   "責務": {"Comment": "JSON-like コメントの読み取り結果を保持する"},
#   "フィールド": {
#     "start": "コメントの先頭行（1始まり）",
#     "values": "キーと値の辞書（エラー時は空）",
#     "error": "形式エラーの説明（正常なら空）",
#     "block": "#58 のブロック記法なら真"
#   }
# }
@dataclass
class Comment:
    """宣言の直前にある JSON-like コメントの読み取り結果。

    責務: コメント本文を正規化し、形式エラーと記法の種類を保持する。
    フィールド:
        start: コメントの先頭行（1始まり）
        values: 日本語・英語のキーをそのまま持つ正規化前の辞書（エラー時は空）
        error: 形式エラーの説明（正常なら空文字）
        block: #58 のブロック記法か（JSON ではない）
    """

    start: int
    values: dict
    error: str
    block: bool


# {
#   "責務": {"Declaration": "検査対象の class_name・内部 class・func の1件を保持する"},
#   "フィールド": {
#     "kind": "class または func",
#     "name": "宣言名",
#     "line": "宣言行（1始まり）",
#     "span_end": "差分判定に使う終端行",
#     "params": "関数の引数名",
#     "excluded": "除外理由（対象なら空）",
#     "comment": "直前の JSON-like コメント（無ければ None）"
#   }
# }
@dataclass
class Declaration:
    """検査対象の class_name・内部 class・func の1件。

    責務: 宣言1件の位置・名前・引数名・除外理由・直前コメントを保持する。
    フィールド:
        kind: "class" または "func"
        name: 宣言名
        line: 宣言行（1始まり）
        span_end: 差分判定に使う終端行（1始まり、func は本体の最終行）
        params: 関数の引数名（class は空）
        excluded: 除外理由（対象なら空文字）
        comment: 直前の JSON-like コメント（無ければ None）
    """

    kind: str
    name: str
    line: int
    span_end: int
    params: list[str]
    excluded: str
    comment: Comment | None


# {
#   "責務": {"Finding": "1件の違反または注意の場所・分類・説明を保持する"},
#   "フィールド": {
#     "path": "リポジトリ相対パス",
#     "line": "宣言行",
#     "kind": "class または func",
#     "name": "宣言名",
#     "category": "違反の分類",
#     "message": "日本語の説明",
#     "gated": "差分が触れた宣言の違反なら真"
#   }
# }
@dataclass
class Finding:
    """1件の違反または注意。

    責務: 違反の場所・分類・説明と、差分による失敗判定の対象かを保持する。
    フィールド:
        path: リポジトリ相対パス（/区切り）
        line: 宣言行（1始まり）
        kind: "class" または "func"
        name: 宣言名
        category: 違反の分類（ERROR_CATEGORIES のいずれか、または warning 系）
        message: 日本語の説明
        gated: 差分が触れた宣言の違反か（失敗判定の対象）
    """

    path: str
    line: int
    kind: str
    name: str
    category: str
    message: str
    gated: bool = False

    # {
    #   "責務": {
    #     "is_error": "分類が失敗候補（error）かを返す"
    #   },
    #   "処理": [
    #     "ERROR_CATEGORIES に分類が含まれるかを見る"
    #   ],
    #   "引数": {},
    #   "戻り値": {
    #     "is_error": "error なら真"
    #   }
    # }
    @property
    def is_error(self) -> bool:
        """error 分類かを返す。

        処理: category が ERROR_CATEGORIES に含まれるかを見る。
        引数: []
        戻り値:
            is_error: error なら真、warning なら偽
        """
        return self.category in ERROR_CATEGORIES


# {
#   "責務": {"_no_duplicate_keys": "JSON オブジェクトの重複キーを例外にする"},
#   "処理": ["同じキーが2回現れたら DuplicateKeyError を投げる", "それ以外は通常の辞書を返す"],
#   "引数": {"pairs": "json が読んだ (キー, 値) の組の一覧"},
#   "戻り値": {"result": "重複のない辞書"}
# }
def _no_duplicate_keys(pairs: list[tuple[str, object]]) -> dict:
    """JSON オブジェクトを辞書にし、重複キーがあれば拒否する。

    処理:
        1. 空の辞書を用意する
        2. 同じキーが既にあれば DuplicateKeyError にする
        3. 値を入れて辞書を返す
    引数:
        pairs: json が読んだ (キー, 値) の組の一覧
    戻り値:
        result: 重複のない辞書
    """
    result: dict = {}
    for key, value in pairs:
        if key in result:
            raise DuplicateKeyError(f"同じキーが重複: {key}")
        result[key] = value
    return result


# {
#   "責務": {"parse_block": "#58 のブロック記法（# { 責務: [ ... ] }）を辞書にする"},
#   "処理": ["空入力を形式エラーにする", "先頭と末尾の波括弧を確認する", "キー行と項目行を読む", "同じ項目名の重複を拒否する"],
#   "引数": {"text": "コメント本文（# を外したもの）"},
#   "戻り値": {"values": "キーごとの項目辞書", "error": "形式エラーの説明（正常なら空）"}
# }
def parse_block(text: str) -> tuple[dict, str]:
    """#58 のブロック記法を辞書へ変換する。

    処理:
        1. 空入力は波括弧が閉じていない形式エラーにする（例外にしない）
        2. 先頭と末尾の波括弧を確認する
        3. 「キー: [」行で項目の並びを開始し、「]」で閉じる
        4. 「名前: 説明」の項目を名前ごとに辞書へ入れる（名前の重複は拒否）
    引数:
        text: コメント本文（# を外したもの）
    戻り値:
        values: キーごとの項目辞書
        error: 形式エラーの説明（正常なら空）
    """
    lines = text.splitlines()
    # 空入力は lines が空になるため、先頭要素を読む前に形式エラーで返す
    if not lines:
        return {}, "ブロック記法の波括弧が閉じていない"
    if lines[0].strip() != "{" or lines[-1].strip() != "}":
        return {}, "ブロック記法の波括弧が閉じていない"
    values: dict = {}
    current: str | None = None
    for raw in lines[1:-1]:
        stripped = raw.strip()
        if not stripped:
            continue
        if current is None:
            empty = BLOCK_EMPTY.match(stripped)
            if empty is not None:
                if empty.group(1) in values:
                    return {}, f"同じキーが重複: {empty.group(1)}"
                values[empty.group(1)] = {}
                continue
            header = BLOCK_HEADER.match(stripped)
            if header is None:
                return {}, f"ブロック記法のキー行を読めない: {stripped}"
            current = header.group(1)
            if current in values:
                return {}, f"同じキーが重複: {current}"
            values[current] = {}
            continue
        if stripped == "]":
            current = None
            continue
        entry = BLOCK_ENTRY.match(stripped)
        if entry is None:
            return {}, f"ブロック記法の項目を読めない: {stripped}"
        name = entry.group(1).strip()
        if name in values[current]:
            return {}, f"同じ項目名が重複: {name}"
        values[current][name] = entry.group(2).strip()
    if current is not None:
        return {}, "ブロック記法の ] がない"
    return values, ""


# {
#   "責務": {"parse_comment_text": "JSON-like コメント本文を JSON かブロック記法として読む"},
#   "処理": ["JSON の開始なら json で読み、重複キーと形式を検査する", "それ以外はブロック記法で読む"],
#   "引数": {"text": "コメント本文（# を外して連結したもの）"},
#   "戻り値": {"values": "キーと値の辞書", "block": "ブロック記法なら真", "error": "形式エラー"}
# }
def parse_comment_text(text: str) -> tuple[dict, bool, str]:
    """コメント本文を JSON またはブロック記法として読む。

    処理:
        1. JSON の開始形（{ の後に "）なら json.loads で読む
        2. JSON の読み取りに失敗したら形式エラーにする
        3. それ以外は parse_block で読む
    引数:
        text: コメント本文（# を外して連結したもの）
    戻り値:
        values: キーと値の辞書（エラー時は空）
        block: ブロック記法なら真
        error: 形式エラーの説明（正常なら空）
    """
    if JSON_START.match(text):
        try:
            value = json.loads(text, object_pairs_hook=_no_duplicate_keys)
        except ValueError as exc:
            return {}, False, f"JSON として読めない: {exc}"
        if not isinstance(value, dict):
            return {}, False, "トップレベルがオブジェクトではない"
        return value, False, ""
    values, error = parse_block(text)
    return values, True, error


def strip_hash(line: str) -> str:
    """コメント行から先頭の # と1つの空白を外す。

    処理:
        1. 先頭の空白を外して # を1つ外す
        2. 直後が空白1つなら外す（インデントは残す）
    引数:
        line: コメント行（# で始まる）
    戻り値:
        body: # を外した行
    """
    body = line.lstrip()[1:]
    return body[1:] if body.startswith(" ") else body


# {
#   "責務": {"read_comment": "宣言行の直上（属性行を飛ばして）の JSON-like コメントを読む"},
#   "処理": ["属性行（@ で始まる行）を飛ばす", "その上の連続した # 行を集める", "本文が { で始まる時だけ読む"],
#   "引数": {"lines": "ファイルの行一覧", "index": "宣言行の位置（0始まり）"},
#   "戻り値": {"comment": "読み取ったコメント。対象外なら None"}
# }
def read_comment(lines: list[str], index: int) -> Comment | None:
    """宣言行の直上にある JSON-like コメントを読む。

    処理:
        1. 宣言行の上にある属性行を飛ばす
        2. 連続した # 行（## を除く）を範囲にする
        3. 本文が { で始まらないならコメントとして扱わない（通常の注釈）
        4. parse_comment_text で読んで結果を返す
    引数:
        lines: ファイルの行一覧
        index: 宣言行の位置（0始まり）
    戻り値:
        comment: 読み取ったコメント。対象外なら None
    """
    end = index - 1
    while end >= 0 and ANNOTATION.match(lines[end]):
        end -= 1
    begin = end
    while begin >= 0 and _is_comment_line(lines[begin]):
        begin -= 1
    begin += 1
    if begin > end:
        return None
    text = "\n".join(strip_hash(line) for line in lines[begin : end + 1]).strip()
    if not text.startswith("{"):
        return None
    values, block, error = parse_comment_text(text)
    return Comment(start=begin + 1, values=values, error=error, block=block)


# {
#   "責務": {
#     "_is_comment_line": "1行が通常の # コメント（## ではない）か判定する"
#   },
#   "処理": [
#     "先頭の空白を外す",
#     "# で始まり ## で始まらないかを見る"
#   ],
#   "引数": {
#     "line": "1行"
#   },
#   "戻り値": {
#     "result": "通常コメントなら真"
#   }
# }
def _is_comment_line(line: str) -> bool:
    """1行が通常の # コメント（## ではない）かを返す。

    処理: 先頭の空白を外し、# で始まり ## で始まらないかを見る。
    引数:
        line: 1行
    戻り値:
        result: # コメントなら真
    """
    stripped = line.lstrip()
    return stripped.startswith("#") and not stripped.startswith("##")


# {
#   "責務": {
#     "indent_of": "行頭の空白の数を返す"
#   },
#   "処理": [
#     "先頭の空白文字を数える"
#   ],
#   "引数": {
#     "line": "1行"
#   },
#   "戻り値": {
#     "width": "先頭の空白文字数"
#   }
# }
def indent_of(line: str) -> int:
    """行頭の空白（タブ・空白）の数を返す。

    処理: 先頭から空白文字を数える。
    引数:
        line: 1行
    戻り値:
        width: 先頭の空白文字数
    """
    return len(line) - len(line.lstrip(" \t"))


# {
#   "責務": {"signature_end": "関数宣言の括弧が閉じる行を探す"},
#   "処理": ["宣言行から括弧の深さを数える", "深さが0に戻った行を終端にする"],
#   "引数": {"lines": "ファイルの行一覧", "index": "宣言行の位置（0始まり）"},
#   "戻り値": {"end": "シグネチャ終端行の位置（0始まり）", "text": "シグネチャの連結文字列"}
# }
def signature_end(lines: list[str], index: int) -> tuple[int, str]:
    """関数シグネチャの終端行と連結文字列を返す。

    処理:
        1. 宣言行から ( と ) の数を数える（文字列内の括弧は考慮しない）
        2. 一度 ( が現れ、深さが0に戻った行を終端にする
    引数:
        lines: ファイルの行一覧
        index: 宣言行の位置（0始まり）
    戻り値:
        end: シグネチャ終端行の位置（0始まり）
        text: シグネチャの連結文字列
    """
    depth = 0
    seen = False
    parts: list[str] = []
    for position in range(index, len(lines)):
        for char in lines[position]:
            if char == "(":
                depth += 1
                seen = True
            elif char == ")":
                depth -= 1
        parts.append(lines[position])
        if seen and depth == 0:
            return position, "\n".join(parts)
    return index, lines[index]


# {
#   "責務": {"parse_params": "関数シグネチャから引数名を順に取り出す"},
#   "処理": ["最初の ( の内側を読む", "深さ0のカンマで分ける（文字列内のカンマは無視）", "各部分の先頭の名前を取る"],
#   "引数": {"signature": "シグネチャの連結文字列"},
#   "戻り値": {"names": "引数名の一覧（宣言順）"}
# }
def parse_params(signature: str) -> list[str]:
    """シグネチャから引数名を宣言順に返す。

    処理:
        1. 最初の ( の後ろを読み、対応する ) で止める
        2. 括弧の深さが0の , で部分に分ける（"..." や '...' の中は分けない）
        3. 各部分の先頭の識別子を引数名にする
    引数:
        signature: シグネチャの連結文字列
    戻り値:
        names: 引数名の一覧（宣言順）
    """
    body = signature[signature.index("(") + 1 :]
    depth = 0
    quote = ""
    parts: list[str] = []
    current: list[str] = []
    for char in body:
        if quote:
            if char == quote:
                quote = ""
        elif char in "\"'":
            quote = char
        elif char in "([{":
            depth += 1
        elif char in ")]}":
            if depth == 0:
                break
            depth -= 1
        elif char == "," and depth == 0:
            parts.append("".join(current))
            current = []
            continue
        current.append(char)
    parts.append("".join(current))
    names: list[str] = []
    for part in parts:
        match = PARAM.match(part)
        if match:
            names.append(match.group(1))
    return names


# {
#   "責務": {"scan_file": "1つの .gd の宣言と、その変数名の一覧を読む"},
#   "処理": ["変数名を集める", "class_name・内部 class・func の行を見つける", "各宣言の引数・終端・除外理由を決める"],
#   "引数": {"text": ".gd ファイルの本文"},
#   "戻り値": {"declarations": "検査対象の宣言一覧", "variables": "ファイル内の var 名の集合"}
# }
def scan_file(text: str) -> tuple[list[Declaration], set[str]]:
    """GDScript 本文から宣言と変数名を読む。

    処理:
        1. var 宣言の名前を集める（フィールド名の照合用）
        2. class_name と内部 class を class 宣言として集める
        3. func を関数宣言として集め、引数名と本体の範囲を求める
        4. 本体が1文以下・1行本体・定型コールバックなら除外理由を付ける
    引数:
        text: .gd ファイルの本文
    戻り値:
        declarations: 検査対象の宣言一覧（行順）
        variables: ファイル内の var 名の集合
    """
    lines = text.splitlines()
    variables = {m.group(1) for line in lines if (m := VAR.match(line))}
    declarations: list[Declaration] = []
    for index, line in enumerate(lines):
        class_match = CLASS_NAME.match(line) or INNER_CLASS.match(line)
        if class_match is not None:
            name = class_match.group("name")
            declarations.append(
                Declaration(
                    kind="class",
                    name=name,
                    line=index + 1,
                    span_end=index + 1,
                    params=[],
                    excluded="",
                    comment=read_comment(lines, index),
                )
            )
            continue
        func_match = FUNC.match(line)
        if func_match:
            declarations.append(_scan_func(lines, index, func_match))
    return declarations, variables


# {
#   "責務": {
#     "_scan_func": "1つの func 宣言を読み Declaration にする"
#   },
#   "処理": [
#     "シグネチャの終端と引数名を求める",
#     "本体の最終行を求める",
#     "本体の文の数と形から除外理由を決める"
#   ],
#   "引数": {
#     "lines": "ファイルの行一覧",
#     "index": "func 行の位置（0始まり）",
#     "match": "FUNC の一致結果"
#   },
#   "戻り値": {
#     "declaration": "func の宣言"
#   }
# }
# {
#   "責務": {
#     "_header_code": "シグネチャ末尾行のコードを行末コメントを除いて返す"
#   },
#   "処理": [
#     "連結文字列の最後の行を取る",
#     "_code_before_comment で文字列リテラルの外の # から後を外す",
#     "右の空白を除く"
#   ],
#   "引数": {
#     "signature": "シグネチャの連結文字列"
#   },
#   "戻り値": {
#     "code": "末尾行のコード部分"
#   }
# }
def _header_code(signature: str) -> str:
    """シグネチャ末尾行のコードを、行末コメントを除いて返す。

    処理: 連結文字列の最後の行から、文字列リテラルの外にある # 以降を外し、右の空白を除く。
    引数:
        signature: シグネチャの連結文字列
    戻り値:
        code: 末尾行のコード部分
    """
    return _code_before_comment(signature.splitlines()[-1]).rstrip()


# {
#   "責務": {"_code_before_comment": "1行から行末コメントの開始位置より前のコードを取り出す"},
#   "処理": ["一重引用符か二重引用符で始まる文字列リテラルの内側では # を無視する", "エスケープ記号の次の1文字は読み飛ばす", "文字列の外の最初の # で切る"],
#   "引数": {"line": "1行分のGDScriptコード"},
#   "戻り値": {"code": "# より前の部分（# が無ければ行全体）"}
# }
def _code_before_comment(line: str) -> str:
    """文字列リテラルを考慮し、行末コメントの # より前のコードを返す。

    処理:
        1. 文字列の外で ' か " が現れたら、その文字を閉じ記号として覚える
        2. 文字列の中では \\ の次の1文字を読み飛ばし、閉じ記号で文字列を終える
        3. 文字列の外で最初に現れた # より前を返す
    引数:
        line: 1行分のGDScriptコード
    戻り値:
        code: # より前の部分（# が無ければ行全体）
    """
    # quote は今いる文字列の閉じ記号（文字列の外では空）
    quote = ""
    escaped = False
    for index, char in enumerate(line):
        if quote:
            # エスケープ直後の1文字は文字列の内容として扱う
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = ""
            continue
        if char in ("'", '"'):
            quote = char
        elif char == "#":
            return line[:index]
    return line


def _scan_func(lines: list[str], index: int, match: re.Match[str]) -> Declaration:
    """1つの func 宣言を読み、Declaration にする。

    処理:
        1. シグネチャの終端と引数名を求める
        2. 本体の最終行（宣言より深い字下げの最後の非空行）を求める
        3. 本体の文の数と宣言の形から除外理由を決める
    引数:
        lines: ファイルの行一覧
        index: func 行の位置（0始まり）
        match: FUNC の一致結果
    戻り値:
        declaration: func の宣言
    """
    indent = indent_of(lines[index])
    name = match.group(2)
    end, signature = signature_end(lines, index)
    last = end
    statements = 0
    for position in range(end + 1, len(lines)):
        line = lines[position]
        if not line.strip():
            continue
        if indent_of(line) <= indent:
            break
        last = position
        if not line.strip().startswith("#"):
            statements += 1
    excluded = ""
    if name in CALLBACK_NAMES:
        excluded = "Godot定型コールバック（暫定除外）"
    elif not _header_code(signature).endswith(":"):
        excluded = "1行本体（暫定除外）"
    elif statements <= 1:
        excluded = "1文の薄いwrapper（暫定除外）"
    comment = read_comment(lines, index)
    return Declaration(
        kind="func",
        name=name,
        line=index + 1,
        span_end=last + 1,
        params=parse_params(signature),
        excluded=excluded,
        comment=comment,
    )


# {
#   "責務": {
#     "entries": "コメントの値を (名前, 説明) の一覧にする"
#   },
#   "処理": [
#     "辞書は組にする",
#     "配列は名前なしの項目にする",
#     "文字列は1項目、空なら0項目にする"
#   ],
#   "引数": {
#     "value": "コメントの値"
#   },
#   "戻り値": {
#     "items": "(名前, 説明) の一覧"
#   }
# }
def entries(value: object) -> list[tuple[str, str]]:
    """キーの値を (名前, 説明) の一覧にする。

    処理:
        1. 辞書ならキーと値の組にする
        2. 配列ならそれぞれを名前なしの項目にする
        3. 文字列なら名前なしの1項目にする（空なら項目なし）
    引数:
        value: コメントの値（辞書・配列・文字列のいずれか）
    戻り値:
        items: (名前, 説明) の一覧
    """
    if isinstance(value, dict):
        return [(str(key), str(text)) for key, text in value.items()]
    if isinstance(value, list):
        return [("", str(text)) for text in value]
    if isinstance(value, str) and value:
        return [("", value)]
    return []


# {
#   "責務": {"check_declaration": "1つの宣言の JSON-like コメントを規約に照らして検査する"},
#   "処理": ["コメントの有無と形式を見る", "キーの別名・重複・未知のキーを見る", "必須キーと未完成を見る", "引数名とフィールド名を実装と照合する"],
#   "引数": {"decl": "検査する宣言", "variables": "ファイル内の var 名の集合"},
#   "戻り値": {"findings": "(分類, 説明) の一覧"}
# }
def check_declaration(decl: Declaration, variables: set[str]) -> list[tuple[str, str]]:
    """1つの宣言を検査し、違反の (分類, 説明) を返す。

    処理:
        1. 除外された宣言は検査しない
        2. コメントが無い・形式が不正なら、それだけを返す
        3. 別名で同じ意味のキーが重複していないか見る
        4. 必須キーの欠落、空の項目（未完成）を見る
        5. 関数は引数名、クラスはフィールド名を実装と照合する
    引数:
        decl: 検査する宣言
        variables: ファイル内の var 名の集合
    戻り値:
        findings: (分類, 説明) の一覧
    """
    if decl.excluded:
        return []
    if decl.comment is None:
        return [("missing_comment", "JSON-like コメントがない")]
    if decl.comment.error:
        return [("format", decl.comment.error)]
    findings: list[tuple[str, str]] = []
    canon: dict[str, object] = {}
    counts: dict[str, int] = {}
    for key, value in decl.comment.values.items():
        japanese = ALIAS_TO_JAPANESE.get(key)
        if japanese is None:
            findings.append(("unknown_key", f"未知のキー: {key}"))
            continue
        counts[japanese] = counts.get(japanese, 0) + 1
        canon[japanese] = value
    for japanese, count in counts.items():
        if count > 1:
            findings.append(("duplicate_key", f"同じ意味のキーが重複: {japanese}"))
    for japanese in REQUIRED_KEYS[decl.kind]:
        if japanese not in canon:
            findings.append(("missing_key", f"必須キー不足: {japanese}"))
    for japanese, value in canon.items():
        items = entries(value)
        if japanese not in MAY_BE_EMPTY and not items:
            findings.append(("incomplete", f"未完成: {japanese} が空"))
        elif any(not text.strip() for _, text in items):
            findings.append(("incomplete", f"未完成: {japanese} に空の項目"))
    if decl.kind == "func" and "引数" in canon:
        documented = _dict_names(canon["引数"])
        expected = set(decl.params)
        if expected and not isinstance(canon["引数"], dict):
            findings.append(("arg_mismatch", "引数が名前付きでない（{引数名: 説明} の形にする）"))
        elif documented != expected:
            missing = sorted(expected - documented)
            extra = sorted(documented - expected)
            findings.append(
                ("arg_mismatch", f"引数名不一致: 実装にありコメントにない {missing} / 逆 {extra}")
            )
    if decl.kind == "class" and "フィールド" in canon:
        unknown = sorted(_dict_names(canon["フィールド"]) - variables)
        if unknown:
            findings.append(("field_mismatch", f"フィールド名が実装に見つからない: {unknown}"))
    if decl.comment.block:
        findings.append(("block_format", "JSON ではない（#58 のブロック記法）"))
    return findings


# {
#   "責務": {
#     "_dict_names": "辞書の値なら名前の集合を返す"
#   },
#   "処理": [
#     "辞書ならキーを集める",
#     "それ以外は空集合にする"
#   ],
#   "引数": {
#     "value": "コメントの値"
#   },
#   "戻り値": {
#     "names": "名前の集合"
#   }
# }
def _dict_names(value: object) -> set[str]:
    """辞書の値なら名前の集合を返し、それ以外は空集合を返す。

    処理: 辞書なら名前を集め、配列や文字列なら空にする。
    引数:
        value: コメントの値
    戻り値:
        names: 名前の集合
    """
    return set(value.keys()) if isinstance(value, dict) else set()


# {
#   "責務": {
#     "parse_changed_lines": "git diff の出力から変更された新ファイルの行番号を集める"
#   },
#   "処理": [
#     "+++ 行で対象ファイルを決める",
#     "@@ 行の新側の範囲を集める",
#     "件数0の削除位置は前後2行を変更扱いにする"
#   ],
#   "引数": {
#     "diff_text": "git diff の出力"
#   },
#   "戻り値": {
#     "changed": "相対パスから行番号集合への辞書"
#   }
# }
def parse_changed_lines(diff_text: str) -> dict[str, set[int]]:
    """git diff --unified=0 の出力から、変更された新ファイルの行番号を集める。

    処理:
        1. +++ 行で対象ファイル（b/ 以降）を決める
        2. @@ 行の +開始,件数 を行番号の集合に入れる
        3. 件数0（削除だけ）は、その位置の前後2行を変更扱いにする
    引数:
        diff_text: git diff の出力
    戻り値:
        changed: リポジトリ相対パスから変更行番号（1始まり）の集合への辞書
    """
    changed: dict[str, set[int]] = {}
    current: str | None = None
    for line in diff_text.splitlines():
        if line.startswith("+++ "):
            target = line[4:]
            current = target[2:] if target.startswith("b/") else None
            if current is not None:
                changed.setdefault(current, set())
        elif current is not None:
            match = HUNK.match(line)
            if match is None:
                continue
            start = max(int(match.group(1)), 1)
            count = int(match.group(2)) if match.group(2) is not None else 1
            if count == 0:
                changed[current].update({start, start + 1})
            else:
                changed[current].update(range(start, start + count))
    return changed


# {
#   "責務": {
#     "changed_lines": ".gd の差分から変更行を集める"
#   },
#   "処理": [
#     "git diff を base と SOURCE_DIR に限定して実行する",
#     "失敗なら CheckError にする",
#     "parse_changed_lines で行番号にする"
#   ],
#   "引数": {
#     "repo": "リポジトリのルート",
#     "base": "比較の基準"
#   },
#   "戻り値": {
#     "changed": "相対パスから行番号集合への辞書"
#   }
# }
# {
#   "責務": {
#     "merge_base": "base と HEAD の共通祖先の commit を返す"
#   },
#   "処理": [
#     "git merge-base base HEAD を実行する",
#     "失敗や空出力なら CheckError にする"
#   ],
#   "引数": {
#     "repo": "リポジトリのルート",
#     "base": "比較の基準"
#   },
#   "戻り値": {
#     "commit": "共通祖先の commit 名"
#   }
# }
def merge_base(repo: Path, base: str) -> str:
    """base と HEAD の共通祖先の commit を返す。

    処理:
        1. git merge-base base HEAD を実行する
        2. 失敗や空出力なら CheckError にする（他者の変更を差分に混ぜない）
    引数:
        repo: リポジトリのルート
        base: 比較の基準（ブランチ名または commit）
    戻り値:
        commit: 共通祖先の commit 名
    """
    try:
        result = subprocess.run(
            ["git", "merge-base", base, "HEAD"],
            cwd=repo,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
    except OSError as exc:
        raise CheckError(f"git を実行できない: {exc}") from None
    commit = result.stdout.strip()
    if result.returncode != 0 or not commit:
        raise CheckError(f"merge-base が取れない: {base}: {result.stderr.strip()}")
    return commit


def changed_lines(repo: Path, base: str) -> dict[str, set[int]]:
    """base と HEAD の共通祖先から作業ツリーまでの差分で、.gd の変更行を集める。

    処理:
        1. merge_base で共通祖先を求め、その commit と作業ツリーの差分を取る（base が進んだ分は含めない）
        2. git diff --unified=0 を SOURCE_DIR に限定して実行する
        3. 失敗したら CheckError にする（違反0として扱わない）
        4. parse_changed_lines で行番号にする
    引数:
        repo: リポジトリのルート
        base: 比較の基準（ブランチ名または commit）
    戻り値:
        changed: リポジトリ相対パスから変更行番号の集合への辞書
    """
    command = [
        "git",
        "-c",
        "core.quotepath=off",
        "diff",
        "--unified=0",
        "--no-color",
        "--no-ext-diff",
        merge_base(repo, base),
        "--",
        SOURCE_DIR,
    ]
    try:
        result = subprocess.run(
            command, cwd=repo, capture_output=True, text=True, encoding="utf-8", check=False
        )
    except OSError as exc:
        raise CheckError(f"git を実行できない: {exc}") from None
    if result.returncode != 0:
        raise CheckError(f"git diff が失敗: {result.stderr.strip()}")
    return parse_changed_lines(result.stdout)


# {
#   "責務": {
#     "source_files": "検査対象の .gd を集める"
#   },
#   "処理": [
#     "SOURCE_DIR の .gd を並べる",
#     "除外ディレクトリを外す",
#     "tests を含めるかを決める",
#     "0件は CheckError にする"
#   ],
#   "引数": {
#     "repo": "リポジトリのルート",
#     "include_tests": "godot/tests を含めるなら真"
#   },
#   "戻り値": {
#     "files": "検査対象の .gd の一覧"
#   }
# }
def source_files(repo: Path, include_tests: bool) -> list[Path]:
    """検査対象の .gd を集める。

    処理:
        1. SOURCE_DIR の下の .gd を並べる
        2. .godot・addons は除外する
        3. tests は include_tests が偽なら除外する
        4. 0件は設定の誤りとして CheckError にする（合格扱いにしない）
    引数:
        repo: リポジトリのルート
        include_tests: godot/tests を含めるなら真
    戻り値:
        files: 検査対象の .gd の一覧
    """
    root = repo / SOURCE_DIR
    if not root.is_dir():
        raise CheckError(f"{SOURCE_DIR}/ が見つからない: {root}")
    files: list[Path] = []
    for path in sorted(root.rglob("*.gd")):
        parts = path.relative_to(root).parts
        if SKIPPED_DIR_NAMES.intersection(parts):
            continue
        if not include_tests and TEST_DIR_NAME in parts[:-1]:
            continue
        files.append(path)
    if not files:
        raise CheckError(f"検査対象の .gd が0件: {root}")
    return files


# {
#   "責務": {"Report": "検査全体の集計と違反一覧を保持する"},
#   "フィールド": {
#     "classes": "class の対象数",
#     "classes_commented": "形式が正しいコメントを持つ class の数",
#     "funcs": "除外を除いた関数の対象数",
#     "funcs_commented": "形式が正しいコメントを持つ関数の数",
#     "excluded": "除外した関数の数",
#     "files": "検査した .gd の数",
#     "findings": "違反と注意の一覧"
#   }
# }
@dataclass
class Report:
    """検査全体の集計と違反一覧。

    責務: 対象数・コメント済み数・違反の件数と一覧を保持する。
    フィールド:
        classes: class の対象数
        classes_commented: 形式が正しいコメントを持つ class の数
        funcs: 除外を除いた関数の対象数
        funcs_commented: 形式が正しいコメントを持つ関数の数
        excluded: 除外した関数の数
        files: 検査した .gd の数
        findings: 違反と注意の一覧
    """

    classes: int = 0
    classes_commented: int = 0
    funcs: int = 0
    funcs_commented: int = 0
    excluded: int = 0
    files: int = 0
    findings: list[Finding] = field(default_factory=list)


# {
#   "責務": {
#     "run_check": "全 .gd を検査し集計と違反一覧を返す"
#   },
#   "処理": [
#     "base があれば変更行を集める",
#     "宣言ごとに集計と違反を作る",
#     "宣言の範囲が変更行に触れたら gated を立てる"
#   ],
#   "引数": {
#     "repo": "リポジトリのルート",
#     "base": "差分の基準（無ければ None）",
#     "include_tests": "godot/tests を含めるなら真"
#   },
#   "戻り値": {
#     "report": "集計と違反一覧"
#   }
# }
def run_check(repo: Path, base: str | None, include_tests: bool) -> Report:
    """全 .gd を検査し、集計と違反一覧を返す。

    処理:
        1. base があれば差分の変更行を集める
        2. 各ファイルの宣言を読み、コメントの有無と違反を集計する
        3. 宣言の範囲が変更行に触れたら gated を立てる
    引数:
        repo: リポジトリのルート
        base: 差分の基準（無ければ None で報告のみ）
        include_tests: godot/tests を含めるなら真
    戻り値:
        report: 集計と違反一覧
    """
    changed = changed_lines(repo, base) if base else None
    report = Report()
    for path in source_files(repo, include_tests):
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise CheckError(f"読めない: {path}: {exc}") from None
        rel = path.relative_to(repo).as_posix()
        report.files += 1
        declarations, variables = scan_file(text)
        for decl in declarations:
            if decl.kind == "class":
                report.classes += 1
            elif decl.excluded:
                report.excluded += 1
                continue
            else:
                report.funcs += 1
            start = decl.comment.start if decl.comment else decl.line
            gated = changed is not None and bool(
                changed.get(rel, set()).intersection(range(start, decl.span_end + 1))
            )
            if decl.comment is not None and not decl.comment.error:
                if decl.kind == "class":
                    report.classes_commented += 1
                else:
                    report.funcs_commented += 1
            for category, message in check_declaration(decl, variables):
                report.findings.append(
                    Finding(
                        path=rel,
                        line=decl.line,
                        kind=decl.kind,
                        name=decl.name,
                        category=category,
                        message=message,
                        gated=gated,
                    )
                )
    return report


# {
#   "責務": {
#     "print_report": "集計と違反を標準出力へ簡潔に表示する"
#   },
#   "処理": [
#     "集計を出す",
#     "失敗候補を先に、既存の違反を後に出す",
#     "limit 件を超えた分は件数だけ出す"
#   ],
#   "引数": {
#     "report": "検査結果",
#     "base": "差分の基準",
#     "limit": "一覧の最大件数"
#   },
#   "戻り値": []
# }
def print_report(report: Report, base: str | None, limit: int) -> None:
    """集計と違反を標準出力へ簡潔に表示する。

    処理:
        1. 集計を1行ずつ出す
        2. 失敗候補（差分の違反）を先に、既存の違反を後に出す
        3. limit件を超えた分は件数だけ出す
    引数:
        report: 検査結果
        base: 差分の基準（無ければ報告のみ）
        limit: 一覧に出す最大件数
    戻り値: []
    """
    errors = [f for f in report.findings if f.is_error]
    warnings = [f for f in report.findings if not f.is_error]
    gated = [f for f in errors if f.gated]
    print(
        f"files {report.files} / class {report.classes_commented}/{report.classes} / "
        f"func {report.funcs_commented}/{report.funcs} (excluded {report.excluded})"
    )
    counts: dict[str, int] = {}
    for finding in report.findings:
        counts[finding.category] = counts.get(finding.category, 0) + 1
    print(
        "errors "
        f"{len(errors)} (gated {len(gated)}) / warnings {len(warnings)} / "
        + ", ".join(f"{key} {value}" for key, value in sorted(counts.items()))
    )
    mode = f"gate on changes vs {base}" if base else "report only"
    print(f"mode: {mode}")
    if base:
        # 差分ゲートでは、失敗候補だけを一覧にし、既存の違反と警告は件数で示す。
        ordered = sorted(gated, key=lambda f: (f.path, f.line))
        if len(ordered) < len(errors) + len(warnings):
            print(
                f"(差分に触れていない違反 {len(errors) - len(gated)} 件、警告 {len(warnings)} 件は件数のみ)"
            )
    else:
        ordered = sorted(errors, key=lambda f: (f.path, f.line)) + sorted(
            warnings, key=lambda f: (f.path, f.line)
        )
    for finding in ordered[:limit]:
        marker = "FAIL" if finding.gated else ("error" if finding.is_error else "warn")
        print(
            f"{marker} {finding.path}:{finding.line} {finding.kind} {finding.name}: "
            f"[{finding.category}] {finding.message}"
        )
    if len(ordered) > limit:
        print(f"... 他 {len(ordered) - limit} 件（--limit で増やせる）")


# {
#   "責務": {
#     "parse_args": "コマンドライン引数を読む"
#   },
#   "処理": [
#     "検査元・基準・テスト同梱・strict・件数を定義する",
#     "解析して返す"
#   ],
#   "引数": {
#     "argv": "引数の一覧（None なら sys.argv）"
#   },
#   "戻り値": {
#     "args": "解析結果"
#   }
# }
def parse_args(argv: list[str] | None) -> argparse.Namespace:
    """コマンドライン引数を読む。

    処理: 検査元・基準・テスト同梱・strict・表示件数を定義して解析する。
    引数:
        argv: 引数の一覧（None なら sys.argv）
    戻り値:
        args: 解析結果
    """
    parser = argparse.ArgumentParser(description="GDScript の JSON-like コメントを検査する")
    parser.add_argument("--repo", default=str(PROJECT_ROOT), help="検査するリポジトリのルート")
    parser.add_argument(
        "--base",
        default=None,
        help="差分の基準。指定すると、差分が触れた宣言の error だけを失敗にする",
    )
    parser.add_argument("--strict", action="store_true", help="error が1件でもあれば失敗にする")
    parser.add_argument("--include-tests", action="store_true", help="godot/tests も検査する")
    parser.add_argument("--limit", type=int, default=DEFAULT_LIMIT, help="表示する最大件数")
    return parser.parse_args(argv)


# {
#   "責務": {
#     "main": "検査を実行し終了コードを返す"
#   },
#   "処理": [
#     "検査を実行する",
#     "実行不能なら2にする",
#     "strict・差分の error で失敗を決める",
#     "それ以外は0にする"
#   ],
#   "引数": {
#     "argv": "引数の一覧（None なら sys.argv）"
#   },
#   "戻り値": {
#     "exit_code": "0 合格、1 違反、2 実行不能"
#   }
# }
def main(argv: list[str] | None = None) -> int:
    """検査を実行し、終了コードを返す。

    処理:
        1. 引数を読み、検査を実行する
        2. 検査できない時は終了コード2にする
        3. strict なら error が1件でも、base 指定なら差分の error が1件でも1にする
        4. それ以外は0にする（報告のみ）
    引数:
        argv: 引数の一覧（None なら sys.argv）
    戻り値:
        exit_code: 0 合格、1 違反、2 実行不能
    """
    args = parse_args(argv)
    try:
        report = run_check(Path(args.repo).resolve(), args.base, args.include_tests)
    except CheckError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print_report(report, args.base, args.limit)
    errors = [f for f in report.findings if f.is_error]
    failed = bool(errors) if args.strict else any(f.gated for f in errors)
    print(f"result: {'FAIL' if failed else 'PASS'}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
