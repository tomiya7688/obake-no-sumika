"""engine/ の公開宣言から仕様索引（docs/spec_index/engine.md）を静的に生成する。

コードは import せず、ast と行の読み取りだけを使う。--check は生成結果と既存ファイルが違う時に終了コード1を返す。
"""

from __future__ import annotations

import argparse
import ast
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SOURCE = "engine"
DEFAULT_OUTPUT = "docs/spec_index/engine.md"
TITLE = "engine の仕様索引"
MISSING_HEADING = "コメントが無い・JSONが壊れている公開宣言"
STALE_MESSAGE = (
    "仕様索引が古い、または無い。`python tools/spec/generate_spec_index.py` で再生成する。"
)


# {"責務": "公開宣言1件の索引情報を保持する",
#  "フィールド": {"kind": "class / method / function のいずれか", "module": "ドット区切りのモジュール名", "qualname": "モジュール内の名前（例: Store.put）", "signature": "宣言の1行シグネチャ", "path": "リポジトリ相対のパス", "line": "宣言の行番号（1始まり）", "block": "読めたJSON風コメント。無い・壊れている時はNone", "error": "問題の説明。問題が無い時はNone"}}
@dataclass(frozen=True)
class Declaration:
    kind: str
    module: str
    qualname: str
    signature: str
    path: str
    line: int
    block: dict[str, Any] | None
    error: str | None


# {"責務": "公開名かどうかを判定する",
#  "処理": ["先頭が _ でない名前を公開とみなす"],
#  "引数": {"name": "宣言の名前"},
#  "戻り値": {"public": "公開名なら True"}}
def _is_public(name: str) -> bool:
    return not name.startswith("_")


# {"責務": "関数・メソッドの1行シグネチャを作る",
#  "処理": ["async の有無を付ける", "引数を ast.unparse で文字列にする", "戻り値の注釈があれば付ける"],
#  "引数": {"node": "関数定義のASTノード"},
#  "戻り値": {"signature": "例: def f(a: int) -> int"}}
def _function_signature(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
    arguments = ast.unparse(node.args)
    returns = "" if node.returns is None else f" -> {ast.unparse(node.returns)}"
    return f"{prefix} {node.name}({arguments}){returns}"


# {"責務": "クラスの1行シグネチャを作る",
#  "処理": ["基底クラスを ast.unparse で並べる", "基底が無ければ名前だけにする"],
#  "引数": {"node": "クラス定義のASTノード"},
#  "戻り値": {"signature": "例: class Store(Base)"}}
def _class_signature(node: ast.ClassDef) -> str:
    bases = ", ".join(ast.unparse(base) for base in node.bases)
    return f"class {node.name}({bases})" if bases else f"class {node.name}"


# {"責務": "宣言の直前にあるJSON風コメントを読み取る",
#  "処理": ["宣言の直前から連続するコメント行を集める", "先頭が { の行から末尾までを1つのJSONとして読む", "JSONとして壊れている時は理由を返す"],
#  "引数": {"lines": "ファイルの全行", "anchor": "宣言（デコレータを含む）の0始まりの行番号"},
#  "戻り値": {"block": "読めたJSONオブジェクト。無い・壊れている時はNone", "error": "問題の説明。問題が無い時はNone"}}
def _read_block(lines: list[str], anchor: int) -> tuple[dict[str, Any] | None, str | None]:
    run: list[str] = []
    index = anchor - 1
    while index >= 0 and lines[index].lstrip().startswith("#"):
        # 行頭の空白と # を外した本文を、上から集める
        run.append(lines[index].lstrip()[1:])
        index -= 1
    run.reverse()
    # 先頭が { の行を JSON の開始とする。その上の通常コメントは対象外
    start = next((i for i, text in enumerate(run) if text.lstrip().startswith("{")), None)
    if start is None:
        return None, "コメントが無い"
    body = run[start:]
    try:
        value = json.loads("\n".join(body))
    except json.JSONDecodeError as exc:
        json_error = f"JSONが壊れている: {exc.msg}（コメント内の{exc.lineno}行目）"
    else:
        if not isinstance(value, dict):
            return None, "JSONがオブジェクトではない"
        return value, None
    # 既存コメントの書式: 「{」行、「キー: [」…「]」の項目行、「}」行（引用符なしのキー）
    closing = next((i for i in range(len(body) - 1, -1, -1) if body[i].strip() == "}"), None)
    if body[0].strip() != "{" or closing is None or closing < 1:
        return None, json_error
    # 引用符つきのキーや行は JSON の書き間違い（カンマ抜けなど）とみなし、簡易形式として受理しない
    if any(line.strip().startswith('"') for line in body[1:closing]):
        return None, json_error
    try:
        return _parse_loose(body[1:closing]), None
    except ValueError as exc:
        return None, f"書式が壊れている: {exc}"


# {"責務": "引用符なしの「キー: 値」「キー: [」…「]」形式のコメント本文を辞書にする",
#  "処理": ["空行を飛ばす", "「キー: [」で項目一覧を開き、「]」だけの行で閉じる", "「キー: 値」は文字列として入れる", "形が合わない行はValueErrorにする"],
#  "引数": {"body": "「{」と「}」の間の行（# を外したもの）"},
#  "戻り値": {"result": "キーと値の辞書"}}
def _parse_loose(body: list[str]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    key: str | None = None
    items: list[str] | None = None
    for raw in body:
        line = raw.strip()
        if not line:
            continue
        if items is not None:
            if line == "]":
                result[key or ""] = items
                key, items = None, None
            else:
                items.append(line)
            continue
        if line.endswith(": ["):
            key, items = line[: -len(": [")].strip(), []
        elif ": " in line:
            name, value = line.split(": ", 1)
            result[name.strip()] = value.strip()
        else:
            raise ValueError(f"項目の形が分からない: {line}")
    if items is not None:
        raise ValueError("「]」で閉じていない項目がある")
    return result


# {"責務": "1つのモジュールから公開宣言を、クラス→そのメソッド→関数の順で集める",
#  "処理": ["ASTのトップレベル文を順に読む", "公開クラスを出し、その直下の公開メソッドを続ける", "最後に公開関数を出す"],
#  "引数": {"module": "モジュール名", "rel": "リポジトリ相対のパス", "source": "ファイル全文", "tree": "構文木"},
#  "戻り値": {"declarations": "宣言の一覧（ソース順）"}}
def _module_declarations(module: str, rel: str, source: str, tree: ast.Module) -> list[Declaration]:
    lines = source.splitlines()
    found: list[Declaration] = []

    # {"責務": "宣言1件を索引の行データにする",
    #  "処理": ["デコレータを含む先頭行の直前からJSON風コメントを読む", "読んだ結果と場所をDeclarationにまとめる"],
    #  "引数": {"kind": "class / method / function", "qualname": "モジュール内の名前", "signature": "1行シグネチャ", "node": "宣言のASTノード"},
    #  "戻り値": {"declaration": "索引の1件分のデータ"}}
    def make(kind: str, qualname: str, signature: str, node: ast.stmt) -> Declaration:
        # デコレータがあれば、コメントはその上に置かれるので先頭の行を使う
        decorators = getattr(node, "decorator_list", [])
        first = min([node.lineno, *[d.lineno for d in decorators]])
        block, error = _read_block(lines, first - 1)
        return Declaration(kind, module, qualname, signature, rel, node.lineno, block, error)

    classes = [n for n in tree.body if isinstance(n, ast.ClassDef) and _is_public(n.name)]
    for cls in classes:
        found.append(make("class", cls.name, _class_signature(cls), cls))
        for item in cls.body:
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and _is_public(item.name):
                found.append(
                    make("method", f"{cls.name}.{item.name}", _function_signature(item), item)
                )
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and _is_public(node.name):
            found.append(make("function", node.name, _function_signature(node), node))
    return found


# {"責務": "engine/ 配下の全モジュールから公開宣言を集める",
#  "処理": ["対象フォルダの .py を相対パス順に読む", "__pycache__ を除く", "各ファイルをASTにして宣言を集める"],
#  "引数": {"root": "リポジトリのルート", "source": "対象フォルダ名（例: engine）"},
#  "戻り値": {"declarations": "モジュール→クラス→関数の順の宣言一覧"}}
def collect_declarations(root: Path, source: str) -> list[Declaration]:
    base = root / source
    paths = sorted(
        (p for p in base.rglob("*.py") if "__pycache__" not in p.parts),
        key=lambda p: p.relative_to(root).as_posix(),
    )
    declarations: list[Declaration] = []
    for path in paths:
        rel = path.relative_to(root).as_posix()
        dotted = rel[: -len(".py")].replace("/", ".")
        module = dotted.removesuffix(".__init__")
        text = path.read_text(encoding="utf-8")
        # ast.parse は解析だけで、モジュールを実行しない
        tree = ast.parse(text, filename=rel)
        declarations.extend(_module_declarations(module, rel, text, tree))
    return declarations


# {"責務": "表のセルに入れる文字列を、Markdownの表が崩れないようにする",
#  "処理": ["| を \\| に置き換える", "改行は空白にする"],
#  "引数": {"text": "セルに入れる文字列"},
#  "戻り値": {"cell": "表のセルとして安全な文字列"}}
def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\r", " ").replace("\n", " ")


# {"責務": "責務の値から1行目だけを取り出す",
#  "処理": ["一覧なら先頭の項目を使う", "文字列なら最初の行だけを残す", "それ以外はそのまま返す"],
#  "引数": {"value": "責務の値（文字列または一覧）"},
#  "戻り値": {"first": "1行目の値"}}
def _first_line(value: object) -> object:
    if isinstance(value, list):
        value = value[0] if value else ""
    if isinstance(value, str):
        return value.splitlines()[0] if value.splitlines() else ""
    return value


# {"責務": "JSONの値を仕様索引の1行の文字列にする",
#  "処理": ["文字列はそのまま使う", "それ以外はJSON表記にする（日本語は残す）"],
#  "引数": {"value": "JSONから読んだ値"},
#  "戻り値": {"text": "表示用の文字列"}}
def _text(value: object) -> str:
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False)


# {"責務": "JSONの1項目を箇条書きの行にする",
#  "処理": ["空の一覧・辞書は [] や {} と書く", "一覧・辞書は子の箇条書きにする", "それ以外は1行にする"],
#  "引数": {"key": "項目名", "value": "項目の値", "indent": "字下げ"},
#  "戻り値": {"lines": "出力する行の一覧"}}
def _entry_lines(key: str, value: object, indent: str) -> list[str]:
    if isinstance(value, list):
        if not value:
            return [f"{indent}- {key}: []"]
        return [f"{indent}- {key}:", *[f"{indent}  - {_text(item)}" for item in value]]
    if isinstance(value, dict):
        if not value:
            return [f"{indent}- {key}: {{}}"]
        return [
            f"{indent}- {key}:",
            *[f"{indent}  - {child}: {_text(child_value)}" for child, child_value in value.items()],
        ]
    return [f"{indent}- {key}: {_text(value)}"]


# {"責務": "宣言一覧から仕様索引のMarkdown全文を作る",
#  "処理": ["問題の無い宣言をモジュールごとに節にする", "問題のある宣言を末尾の表にまとめる", "改行をLFに統一して末尾に改行を付ける"],
#  "引数": {"declarations": "collect_declarations の結果", "source": "対象フォルダ名"},
#  "戻り値": {"markdown": "生成したMarkdown全文"}}
def render(declarations: list[Declaration], source: str) -> str:
    out: list[str] = [
        f"# {TITLE}",
        "",
        "このファイルは `tools/spec/generate_spec_index.py` が生成する。直接編集せず、宣言の直前のJSON風コメントを直してから再生成する。",
        "",
        f"対象: `{source}/` の公開するクラス・メソッド・関数。コードは import せず、ASTと行の読み取りだけで集めている。",
        "",
    ]
    good = [d for d in declarations if d.block is not None]
    bad = [d for d in declarations if d.block is None]
    current_module: str | None = None
    for decl in good:
        if decl.module != current_module:
            current_module = decl.module
            out.extend([f"## `{decl.path}`", ""])
        out.extend(
            [
                f"### `{decl.module}.{decl.qualname}`",
                "",
                f"- 種類: {decl.kind}",
                f"- シグネチャ: `{decl.signature}`",
                f"- 場所: `{decl.path}:{decl.line}`",
            ]
        )
        assert decl.block is not None
        for key, value in decl.block.items():
            # 責務は1行目だけを出し、詳細は宣言の直前のコメントで読む
            shown = _first_line(value) if key == "責務" else value
            out.extend(_entry_lines(key, shown, ""))
        out.append("")
    out.extend([f"## {MISSING_HEADING}", ""])
    if not bad:
        out.extend(["なし。", ""])
    else:
        out.extend(["| 場所 | 宣言 | 状態 |", "| --- | --- | --- |"])
        for decl in bad:
            out.append(
                f"| `{decl.path}:{decl.line}` | `{decl.module}.{decl.qualname}` | "
                f"{_cell(decl.error or '')} |"
            )
        out.append("")
    return "\n".join(out) + "\n"


# {"責務": "指定フォルダの仕様索引を文字列として生成する",
#  "処理": ["宣言を集める", "Markdownを作る"],
#  "引数": {"root": "リポジトリのルート", "source": "対象フォルダ名"},
#  "戻り値": {"markdown": "生成したMarkdown全文"}}
def build_index(root: Path, source: str) -> str:
    return render(collect_declarations(root, source), source)


# {"責務": "コマンドラインから仕様索引を生成するか、既存ファイルとの差を検査する",
#  "処理": ["引数を読む", "生成結果を作る", "--check なら既存ファイルと比べて差があれば1を返す", "それ以外はファイルへ書く"],
#  "引数": {"argv": "コマンドライン引数（省略時は sys.argv）"},
#  "戻り値": {"exit_code": "0=成功、1=--checkで差あり、2=ソースの構文エラー"}}
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="engine/ の仕様索引を生成する")
    parser.add_argument("--root", type=Path, default=ROOT, help="リポジトリのルート")
    parser.add_argument("--source", default=DEFAULT_SOURCE, help="対象フォルダ名")
    parser.add_argument("--output", default=DEFAULT_OUTPUT, help="出力先（ルートからの相対パス）")
    parser.add_argument("--check", action="store_true", help="既存ファイルと差があれば終了コード1")
    args = parser.parse_args(argv)
    root: Path = args.root
    try:
        expected = build_index(root, args.source).encode("utf-8")
    except SyntaxError as exc:
        print(f"構文エラーのため生成しない: {exc}", file=sys.stderr)
        return 2
    output = root / args.output
    if args.check:
        # 既存ファイルのCRLFはGitの改行変換によるものとして、LFに直して比べる
        current = output.read_bytes().replace(b"\r\n", b"\n") if output.exists() else None
        if current != expected:
            print(STALE_MESSAGE, file=sys.stderr)
            return 1
        return 0
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(expected)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
