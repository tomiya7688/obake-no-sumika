from __future__ import annotations

import contextlib
import io
import subprocess
import tempfile
import unittest
from pathlib import Path

from tools.quality.script.check_gdscript_comments import (
    _header_code,
    check_declaration,
    main,
    parse_block,
    parse_changed_lines,
    run_check,
    scan_file,
)


# {"責務": {"categories": "GDScript本文の違反分類を返す"}, "処理": ["宣言を読む", "各宣言を検査する", "分類を集める"], "引数": {"text": "GDScript本文"}, "戻り値": {"result": "違反の分類一覧"}}
def categories(text: str) -> list[str]:
    """GDScript 本文を検査し、違反の分類一覧を返す。

    処理:
        1. scan_file で宣言と変数名を読む
        2. 各宣言を check_declaration で検査する
        3. 分類だけを集める
    引数:
        text: GDScript 本文
    戻り値:
        result: 違反の分類一覧
    """
    declarations, variables = scan_file(text)
    result: list[str] = []
    for decl in declarations:
        result.extend(category for category, _ in check_declaration(decl, variables))
    return result


VALID_CLASS = """# {"責務": "キャラクターの状態を持つ", "フィールド": {"position": "現在位置"}}
class_name Sample
var position := 0.0

# {"責務": {"step": "位置を進める"}, "処理": ["移動量を作る", "位置へ足す"], "引数": {"delta": "経過秒"}, "戻り値": []}
func step(delta: float) -> void:
\tvar move := delta
\tposition += move
"""


# {"責務": {"GdscriptCommentTests": "検査器の合格・違反・差分判定を単体テストで確かめる"}, "フィールド": {}}
OLD_A = "func old() -> void:\n\tprint(1)\n\tprint(2)\n"
KEEP_B = "func keep(x: int) -> void:\n\tprint(x)\n\tprint(x)\n"


class GdscriptCommentTests(unittest.TestCase):
    # {"責務": {"test_valid_json_comments_pass": "正しいJSON-likeコメントを合格にする"}, "処理": ["正しい宣言を検査する", "違反が0件か確認する"], "引数": {}, "戻り値": []}
    def test_valid_json_comments_pass(self) -> None:
        self.assertEqual(categories(VALID_CLASS), [])

    # {"責務": {"test_missing_required_key_is_error": "処理キーの欠落を必須キー不足にする"}, "処理": ["処理キーを省く", "分類を確認する"], "引数": {}, "戻り値": []}
    def test_missing_required_key_is_error(self) -> None:
        text = VALID_CLASS.replace('"処理": ["移動量を作る", "位置へ足す"], ', "")
        self.assertEqual(categories(text), ["missing_key"])

    # {"責務": {"test_argument_name_mismatch_is_error": "引数名の食い違いを検出する"}, "処理": ["別名の引数をコメントに書く", "分類を確認する"], "引数": {}, "戻り値": []}
    def test_argument_name_mismatch_is_error(self) -> None:
        text = VALID_CLASS.replace('"引数": {"delta"', '"引数": {"other"')
        self.assertEqual(categories(text), ["arg_mismatch"])

    # {"責務": {"test_unnamed_argument_list_is_error": "引数が名前なしの配列なら検出する"}, "処理": ["配列の引数を書く", "分類を確認する"], "引数": {}, "戻り値": []}
    def test_unnamed_argument_list_is_error(self) -> None:
        text = VALID_CLASS.replace('"引数": {"delta": "経過秒"}', '"引数": ["経過秒"]')
        self.assertEqual(categories(text), ["arg_mismatch"])

    # {"責務": {"test_alias_duplicate_is_error": "別名と日本語キーの重複を検出する"}, "処理": ["Responsibility を併記する", "分類を確認する"], "引数": {}, "戻り値": []}
    def test_alias_duplicate_is_error(self) -> None:
        text = VALID_CLASS.replace(
            '"責務": {"step": "位置を進める"}',
            '"責務": {"step": "位置を進める"}, "Responsibility": {"step": "重複"}',
        )
        self.assertEqual(categories(text), ["duplicate_key"])

    # {"責務": {"test_missing_comment_is_error": "コメントが無い宣言を検出する"}, "処理": ["コメントなしの func を書く", "分類を確認する"], "引数": {}, "戻り値": []}
    def test_missing_comment_is_error(self) -> None:
        text = "func step(delta: float) -> void:\n\tvar move := delta\n\tprint(move)\n"
        self.assertEqual(categories(text), ["missing_comment"])

    # {"責務": {"test_plain_comment_is_not_json_like": "通常の注釈だけの宣言を未コメントとして扱う"}, "処理": ["{ で始まらない注釈を書く", "分類を確認する"], "引数": {}, "戻り値": []}
    def test_plain_comment_is_not_json_like(self) -> None:
        text = (
            "# 普通の注釈\nfunc step(delta: float) -> void:\n\tvar move := delta\n\tprint(move)\n"
        )
        self.assertEqual(categories(text), ["missing_comment"])

    # {"責務": {"test_invalid_json_is_format_error": "JSONとして読めない形式を形式エラーにする"}, "処理": ["末尾カンマを書く", "分類を確認する"], "引数": {}, "戻り値": []}
    def test_invalid_json_is_format_error(self) -> None:
        text = VALID_CLASS.replace('"戻り値": []}', '"戻り値": [],}')
        self.assertEqual(categories(text), ["format"])

    # {"責務": {"test_duplicate_json_key_is_format_error": "JSONの同じキーの重複を形式エラーにする"}, "処理": ["同じキーを2回書く", "分類を確認する"], "引数": {}, "戻り値": []}
    def test_duplicate_json_key_is_format_error(self) -> None:
        text = VALID_CLASS.replace('"戻り値": []}', '"戻り値": [], "戻り値": []}')
        self.assertEqual(categories(text), ["format"])

    # {"責務": {"test_block_form_passes_with_warning_only": "ブロック記法を合格にし、JSONでないことを警告する"}, "処理": ["#58形式で書く", "警告の分類を確認する"], "引数": {}, "戻り値": []}
    def test_block_form_passes_with_warning_only(self) -> None:
        text = """# {
#   責務: [
#     step: 位置を進める
#   ]
#   処理: [
#     1: 移動量を作る
#   ]
#   引数: [
#     delta: 経過秒
#   ]
#   戻り値: []
# }
func step(delta: float) -> void:
\tvar move := delta
\tprint(move)
"""
        declarations, variables = scan_file(text)
        findings = check_declaration(declarations[0], variables)
        self.assertEqual([category for category, _ in findings], ["block_format"])

    # {"責務": {"test_empty_template_is_incomplete_warning": "空の処理を未完成の警告にする"}, "処理": ["処理を空の配列にする", "警告の分類を確認する"], "引数": {}, "戻り値": []}
    def test_empty_template_is_incomplete_warning(self) -> None:
        text = VALID_CLASS.replace('"処理": ["移動量を作る", "位置へ足す"]', '"処理": []')
        declarations, variables = scan_file(text)
        findings = check_declaration(declarations[1], variables)
        self.assertEqual([category for category, _ in findings], ["incomplete"])

    # {"責務": {"test_parse_block_empty_input_is_error": "空入力を例外にせず形式エラーで返す"}, "処理": ["空文字を parse_block に渡す", "値が空でエラーが入ることを確認する"], "引数": {}, "戻り値": []}
    def test_parse_block_empty_input_is_error(self) -> None:
        values, error = parse_block("")
        self.assertEqual(values, {})
        self.assertNotEqual(error, "")

    # {"責務": {"test_parse_block_reads_valid_block": "正しいブロック記法は値と空のエラーを返す"}, "処理": ["キーと項目を1つずつ書く", "辞書とエラーの空文字を確認する"], "引数": {}, "戻り値": []}
    def test_parse_block_reads_valid_block(self) -> None:
        values, error = parse_block("{\nstep: [\nmove: 位置を進める\n]\n}")
        self.assertEqual(values, {"step": {"move": "位置を進める"}})
        self.assertEqual(error, "")

    # {"責務": {"test_header_code_keeps_hash_inside_string": "文字列リテラル内の # で後続のコードを切らない"}, "処理": ["既定値に # を含むシグネチャを渡す", "コードが切れていないことを確認する"], "引数": {}, "戻り値": []}
    def test_header_code_keeps_hash_inside_string(self) -> None:
        self.assertEqual(
            _header_code('func f(a: String = "a#b") -> void:'),
            'func f(a: String = "a#b") -> void:',
        )
        self.assertEqual(
            _header_code("func f(a := 'x#y') -> void:"),
            "func f(a := 'x#y') -> void:",
        )

    # {"責務": {"test_header_code_handles_escaped_quote": "エスケープされた引用符の後の # を文字列の外として扱う"}, "処理": ["エスケープされた引用符を含む文字列の後に実コメントを書く", "コメントだけが切られることを確認する"], "引数": {}, "戻り値": []}
    def test_header_code_handles_escaped_quote(self) -> None:
        self.assertEqual(
            _header_code('func f(a := "q\\"#") -> void:  # 注 #2'),
            'func f(a := "q\\"#") -> void:',
        )

    # {"責務": {"test_header_code_cuts_real_comment": "文字列の外の # は従来どおり行末コメントとして切る"}, "処理": ["行末コメント付きのシグネチャを渡す", "コメントを除いたコードを確認する"], "引数": {}, "戻り値": []}
    def test_header_code_cuts_real_comment(self) -> None:
        self.assertEqual(
            _header_code("func f() -> void:  # 注釈 #1"),
            "func f() -> void:",
        )

    # {"責務": {"test_field_name_missing_in_code_is_error": "実装にないフィールド名を検出する"}, "処理": ["存在しない変数名を書く", "分類を確認する"], "引数": {}, "戻り値": []}
    def test_field_name_missing_in_code_is_error(self) -> None:
        text = VALID_CLASS.replace('"position": "現在位置"', '"speed": "現在位置"')
        self.assertEqual(categories(text), ["field_mismatch"])

    # {"責務": {"test_thin_wrapper_and_callback_are_excluded": "薄いwrapperと定型コールバックを検査対象から外す"}, "処理": ["1文の関数と_readyを書く", "対象外の件数を確認する"], "引数": {}, "戻り値": []}
    def test_thin_wrapper_and_callback_are_excluded(self) -> None:
        text = "func value() -> int:\n\treturn 1\n\n\nfunc _ready():\n\tvar a := 1\n\tprint(a)\n"
        declarations, _ = scan_file(text)
        self.assertEqual([decl.excluded != "" for decl in declarations], [True, True])
        self.assertEqual(categories(text), [])

    # {"責務": {"test_annotation_between_comment_and_func_is_allowed": "属性行の挟まったコメントを正しく対応させる"}, "処理": ["@warning_ignore を挟む", "違反が0件か確認する"], "引数": {}, "戻り値": []}
    def test_annotation_between_comment_and_func_is_allowed(self) -> None:
        text = VALID_CLASS.replace("func step", '@warning_ignore("unused_parameter")\nfunc step')
        self.assertEqual(categories(text), [])

    # {"責務": {"test_parse_changed_lines_reads_new_side": "差分の行番号の集め方を確かめる"}, "処理": ["追加と削除の行を含む diff を読む", "行の集合を確認する"], "引数": {}, "戻り値": []}
    def test_parse_changed_lines_reads_new_side(self) -> None:
        diff = (
            "diff --git a/godot/a.gd b/godot/a.gd\n"
            "+++ b/godot/a.gd\n"
            "@@ -10,0 +11,2 @@\n"
            "@@ -20 +30 @@\n"
            "+++ /dev/null\n"
            "@@ -1 +0,0 @@\n"
        )
        self.assertEqual(parse_changed_lines(diff), {"godot/a.gd": {11, 12, 30}})

    # {"責務": {"test_gate_marks_only_changed_declarations": "差分が触れた宣言の違反だけを失敗候補にする"}, "処理": ["既存の違反と新規の違反を作る", "gated の付き方を確認する"], "引数": {}, "戻り値": []}
    def test_gate_marks_only_changed_declarations(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            scripts = repo / "godot" / "scripts"
            scripts.mkdir(parents=True)
            target = scripts / "a.gd"
            target.write_text("func old() -> void:\n\tprint(1)\n\tprint(2)\n", encoding="utf-8")
            git(repo, "init", "-q")
            git(repo, "add", "-A")
            git(repo, "commit", "-q", "-m", "base")
            with target.open("a", encoding="utf-8") as handle:
                handle.write("\nfunc added() -> void:\n\tprint(3)\n\tprint(4)\n")
            report = run_check(repo, "HEAD", include_tests=False)
            gated = {f.name: f.gated for f in report.findings if f.category == "missing_comment"}
            self.assertEqual(gated, {"old": False, "added": True})

    # {"責務": {"test_exit_codes_for_report_and_strict_modes": "終了コードを報告のみと厳格モードで分ける"}, "処理": ["違反のある一時リポジトリを作る", "既定と strict の終了コードを比べる"], "引数": {}, "戻り値": []}
    def test_exit_codes_for_report_and_strict_modes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            scripts = repo / "godot" / "scripts"
            scripts.mkdir(parents=True)
            (scripts / "a.gd").write_text("func old() -> void:\n\tprint(1)\n\tprint(2)\n", "utf-8")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(["--repo", str(repo)]), 0)
                self.assertEqual(main(["--repo", str(repo), "--strict"]), 1)

    # {"責務": {"test_missing_source_dir_is_configuration_error": "検査対象が無い時に合格扱いしないことを確かめる"}, "処理": ["godot の無いリポジトリを指定する", "終了コード2を確認する"], "引数": {}, "戻り値": []}
    def test_missing_source_dir_is_configuration_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(main(["--repo", tmp]), 2)

    # {"責務": {"test_trailing_comment_after_colon_is_not_inline_body": "行末注釈つきのコロンを1行本体と誤判定しない"}, "処理": ["行末注釈つきの関数を書く", "除外されていないことを確認する"], "引数": {}, "戻り値": []}
    def test_trailing_comment_after_colon_is_not_inline_body(self) -> None:
        declarations, _ = scan_file("func value() -> void:  # 注釈\n\tprint(1)\n\tprint(2)\n")
        self.assertEqual(declarations[0].excluded, "")

    # {"責務": {"test_gate_uses_merge_base_not_moved_base": "base が進んでも差分は分岐点からだけ数える"}, "処理": ["分岐後に base だけを進める", "作業枝の変更だけが失敗候補になることを確認する"], "引数": {}, "戻り値": []}
    def test_gate_uses_merge_base_not_moved_base(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            scripts = repo / "godot" / "scripts"
            scripts.mkdir(parents=True)
            (scripts / "a.gd").write_text(OLD_A, encoding="utf-8")
            (scripts / "b.gd").write_text(KEEP_B, encoding="utf-8")
            git(repo, "init", "-q")
            git(repo, "symbolic-ref", "HEAD", "refs/heads/main")
            git(repo, "add", "-A")
            git(repo, "commit", "-q", "-m", "base")
            git(repo, "checkout", "-q", "-b", "feature")
            with (scripts / "a.gd").open("a", encoding="utf-8") as handle:
                handle.write("\nfunc mine() -> void:\n\tprint(3)\n\tprint(4)\n")
            git(repo, "commit", "-q", "-am", "feature")
            git(repo, "checkout", "-q", "main")
            with (scripts / "b.gd").open("a", encoding="utf-8") as handle:
                handle.write("\nfunc theirs() -> void:\n\tprint(5)\n\tprint(6)\n")
            git(repo, "commit", "-q", "-am", "main moves")
            git(repo, "checkout", "-q", "feature")
            report = run_check(repo, "main", include_tests=False)
            gated = {f.name: f.gated for f in report.findings if f.category == "missing_comment"}
            self.assertEqual(gated, {"old": False, "mine": True, "keep": False})


# {
#   "責務": {
#     "git": "一時リポジトリで git コマンドを実行する"
#   },
#   "処理": [
#     "指定リポジトリで git を実行する",
#     "失敗なら例外にする"
#   ],
#   "引数": {
#     "repo": "一時リポジトリのルート",
#     "args": "git に渡す引数"
#   },
#   "戻り値": []
# }
def git(repo: Path, *args: str) -> None:
    """一時リポジトリで git コマンドを実行する。

    処理: 指定したリポジトリで git を実行し、失敗なら例外にする。
    引数:
        repo: 一時リポジトリのルート
        args: git に渡す引数
    戻り値: []
    """
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=test",
            "-c",
            "user.email=test@example.invalid",
            *args,
        ],
        cwd=repo,
        check=True,
        capture_output=True,
    )


if __name__ == "__main__":
    unittest.main()
