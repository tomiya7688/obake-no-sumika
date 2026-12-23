"""評価スクリプトの確認を pass / fail / skip / environment error に区別できることを確認する。"""

import io
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

PROJECT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_DIR))

from scripts.evaluate_project import (  # noqa: E402
    CheckEnvironmentError,
    classify_result,
    main,
    probe_tkinter,
    run_check,
)

ENV_ALL = {"tkinter": True, "godot": True}
ENV_NO_GODOT = {"tkinter": True, "godot": False}
ENV_NO_TK_NO_GODOT = {"tkinter": False, "godot": False}


# {
#   "責務": "main の結果表から、確認名に対応する状態名を取り出す",
#   "処理": "行末が確認名と一致する行を探し、先頭の状態名（空白を除いた部分）を返す",
#   "引数": {"text": "main の標準出力全体", "label": "確認名"},
#   "戻り値": "状態名。見つからない場合は空文字"
# }
def status_of(text: str, label: str) -> str:
    for line in text.splitlines():
        if line.startswith("  ") and line.endswith(" " + label):
            return line[2 : -len(label)].strip()
    return ""


# {
#   "責務": "分類規則が pass / fail / skip / environment error を正しく分けることを確認する",
#   "フィールド": []
# }
class ClassifyResultTests(unittest.TestCase):
    # {
    #   "責務": "成功し環境も揃っている確認は pass になることを確認する",
    #   "処理": "環境不足が無い状態で classify_result に成功を渡す",
    #   "引数": [],
    #   "戻り値": []
    # }
    def test_success_without_missing_environment_is_pass(self):
        self.assertEqual(classify_result("py_compile", True, set()), "pass")

    # {
    #   "責務": "環境不足で単体テストが skip されたとき、非 CI では skip になることを確認する",
    #   "処理": "tkinter 無しで成功を渡し、strict を指定しない",
    #   "引数": [],
    #   "戻り値": []
    # }
    def test_unit_tests_success_with_missing_environment_is_skip(self):
        self.assertEqual(classify_result("unit tests", True, {"tkinter"}), "skip")

    # {
    #   "責務": "CI（strict）では、環境不足で単体テストが skip されたとき environment error になることを確認する",
    #   "処理": "tkinter 無しで成功を strict 付きで渡す",
    #   "引数": [],
    #   "戻り値": []
    # }
    def test_unit_tests_skipped_for_environment_are_environment_error_in_strict_mode(self):
        self.assertEqual(
            classify_result("unit tests", True, {"tkinter"}, strict=True), "environment error"
        )

    # {
    #   "責務": "単体テストの失敗は、環境が無くても fail になることを確認する",
    #   "処理": "tkinter 無しで失敗を渡す",
    #   "引数": [],
    #   "戻り値": []
    # }
    def test_unit_tests_failure_is_fail_even_without_tkinter(self):
        self.assertEqual(classify_result("unit tests", False, {"tkinter"}), "fail")

    # {
    #   "責務": "Godot が無いことで失敗した確認が environment error になることを確認する",
    #   "処理": "godot 無しで Godot 確認の失敗を渡す",
    #   "引数": [],
    #   "戻り値": []
    # }
    def test_godot_check_failure_without_godot_is_environment_error(self):
        self.assertEqual(
            classify_result("required Godot smoke", False, {"godot"}), "environment error"
        )

    # {
    #   "責務": "Godot があるのに Godot 確認が失敗した場合は fail になることを確認する",
    #   "処理": "環境不足無しで Godot 確認の失敗を渡す",
    #   "引数": [],
    #   "戻り値": []
    # }
    def test_godot_check_failure_with_godot_is_fail(self):
        self.assertEqual(classify_result("required Godot smoke", False, set()), "fail")


# {
#   "責務": "起動できないコマンドと tkinter の判定が、失敗ではなく環境の扱いになることを確認する",
#   "フィールド": []
# }
class RunCheckTests(unittest.TestCase):
    # {
    #   "責務": "存在しない実行ファイルは CheckEnvironmentError になることを確認する",
    #   "処理": "存在しないコマンドを run_check に渡し、例外が出ることを見る",
    #   "引数": [],
    #   "戻り値": []
    # }
    def test_command_that_cannot_start_raises_environment_error(self):
        with redirect_stdout(io.StringIO()), self.assertRaises(CheckEnvironmentError):
            run_check("missing command", ["__no_such_command_for_evaluate_test__"], {})

    # {
    #   "責務": "存在しない Python では tkinter が無いと判定されることを確認する",
    #   "処理": "存在しないパスを probe_tkinter に渡し、False を確かめる",
    #   "引数": [],
    #   "戻り値": []
    # }
    def test_missing_python_is_not_tkinter(self):
        self.assertFalse(probe_tkinter(Path("E:/__no_such_python__/python.exe")))


# {
#   "責務": "main の終了コードと結果表が状態区分と一致することを確認する",
#   "フィールド": []
# }
class MainStatusTests(unittest.TestCase):
    # {
    #   "責務": "CI で Godot が無い場合、環境エラーとして非0で終わることを確認する",
    #   "処理": "Godot 無しの環境で --require-godot を指定し、Godot 確認だけ失敗させる",
    #   "引数": [],
    #   "戻り値": []
    # }
    def test_required_mode_without_godot_is_environment_error_and_fails(self):
        # Godot 確認だけを失敗させる差し替え
        def fake_run(label, *_):
            return label != "required Godot smoke"

        with (
            patch("scripts.evaluate_project.probe_environment", return_value=ENV_NO_GODOT),
            patch("scripts.evaluate_project.run_check", side_effect=fake_run),
            patch("scripts.evaluate_project.validate_runtime_log", return_value=True),
            redirect_stdout(io.StringIO()) as output,
        ):
            self.assertEqual(main(["--require-godot", "--frames", "12"]), 1)
        self.assertEqual(status_of(output.getvalue(), "required Godot smoke"), "environment error")
        self.assertIn("FAILED: required Godot smoke", output.getvalue())

    # {
    #   "責務": "CI で tkinter が無い場合、単体テストが黙って skip されず非0で終わることを確認する",
    #   "処理": "tkinter 無し・Godot 有りで --require-godot を指定し、全確認を成功させる",
    #   "引数": [],
    #   "戻り値": []
    # }
    def test_required_mode_without_tkinter_fails_instead_of_silently_skipping(self):
        with (
            patch(
                "scripts.evaluate_project.probe_environment",
                return_value={"tkinter": False, "godot": True},
            ),
            patch("scripts.evaluate_project.run_check", return_value=True),
            patch("scripts.evaluate_project.validate_runtime_log", return_value=True),
            redirect_stdout(io.StringIO()) as output,
        ):
            self.assertEqual(main(["--require-godot", "--frames", "12"]), 1)
        self.assertEqual(status_of(output.getvalue(), "unit tests"), "environment error")
        self.assertIn("FAILED: unit tests", output.getvalue())

    # {
    #   "責務": "環境不足の skip だけでは、非 CI の終了コードが0のままになることを確認する",
    #   "処理": "tkinter と Godot が無い環境で、全確認を成功させて main を実行する",
    #   "引数": [],
    #   "戻り値": []
    # }
    def test_skip_only_keeps_exit_zero(self):
        with (
            patch("scripts.evaluate_project.probe_environment", return_value=ENV_NO_TK_NO_GODOT),
            patch("scripts.evaluate_project.run_check", return_value=True),
            patch("scripts.evaluate_project.validate_runtime_log", return_value=True),
            redirect_stdout(io.StringIO()) as output,
        ):
            self.assertEqual(main([]), 0)
        text = output.getvalue()
        self.assertEqual(status_of(text, "unit tests"), "skip")
        self.assertIn("ALL CHECKS PASSED", text)

    # {
    #   "責務": "単体テストの失敗が fail として表示されることを確認する",
    #   "処理": "単体テストだけ失敗させ、結果表の状態を調べる",
    #   "引数": [],
    #   "戻り値": []
    # }
    def test_failed_check_is_fail_not_environment_error(self):
        # 単体テストだけを失敗させる差し替え
        def fake_run(label, *_):
            return label != "unit tests"

        with (
            patch("scripts.evaluate_project.probe_environment", return_value=ENV_ALL),
            patch("scripts.evaluate_project.run_check", side_effect=fake_run),
            patch("scripts.evaluate_project.validate_runtime_log", return_value=True),
            redirect_stdout(io.StringIO()) as output,
        ):
            self.assertEqual(main([]), 1)
        self.assertEqual(status_of(output.getvalue(), "unit tests"), "fail")

    # {
    #   "責務": "起動できなかった確認が environment error として非0になることを確認する",
    #   "処理": "py_compile だけ CheckEnvironmentError を送出させ、結果表と終了コードを調べる",
    #   "引数": [],
    #   "戻り値": []
    # }
    def test_check_that_cannot_start_is_environment_error_and_fails(self):
        # py_compile だけ起動できなかったことにする差し替え
        def fake_run(label, *_):
            if label == "py_compile":
                raise CheckEnvironmentError(label)
            return True

        with (
            patch("scripts.evaluate_project.probe_environment", return_value=ENV_ALL),
            patch("scripts.evaluate_project.run_check", side_effect=fake_run),
            patch("scripts.evaluate_project.validate_runtime_log", return_value=True),
            redirect_stdout(io.StringIO()) as output,
        ):
            self.assertEqual(main([]), 1)
        self.assertEqual(status_of(output.getvalue(), "py_compile"), "environment error")
        self.assertIn("FAILED: py_compile", output.getvalue())


if __name__ == "__main__":
    unittest.main()
