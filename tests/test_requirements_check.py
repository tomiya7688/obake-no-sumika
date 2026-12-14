"""importできても要求版を外れた古い依存を、起動前に検出できること（#29）を確かめる。"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "security" / "script" / "requirements_check.py"
if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(ROOT))

from tools.security.script import launch, requirements_check


def run_check(text: str) -> subprocess.CompletedProcess[str]:
    """実際のスクリプトを別プロセスで、与えた requirements に対して動かす。"""
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "requirements.txt"
        path.write_text(text, encoding="utf-8")
        return subprocess.run(
            [sys.executable, "-I", "-B", str(SCRIPT), str(path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )


class RequirementsCheckTests(unittest.TestCase):
    def test_old_importable_version_is_reported(self) -> None:
        problems = requirements_check.unsatisfied(
            "pygame>=2.5.2,<3\nPillow>=10.0\n", {"pygame": "1.9.6", "Pillow": "10.2.0"}
        )
        self.assertEqual(len(problems), 1)
        self.assertIn("pygame", problems[0])
        self.assertIn("1.9.6", problems[0])

    def test_new_enough_versions_and_comments_pass(self) -> None:
        text = "# 依存\npygame>=2.5.2,<3  # ゲーム\n\n-r other.txt\nPillow>=10.0\n"
        self.assertEqual(
            requirements_check.unsatisfied(text, {"pygame": "2.6.1", "Pillow": "11.0.0"}), []
        )

    def test_upper_bound_and_missing_package_are_reported(self) -> None:
        problems = requirements_check.unsatisfied(
            "pygame>=2.5.2,<3\nPillow>=10.0\n", {"pygame": "3.0.0"}
        )
        self.assertEqual(len(problems), 2)
        self.assertIn("未導入", problems[1])

    def test_bad_line_is_an_error(self) -> None:
        with self.assertRaises(ValueError):
            requirements_check.unsatisfied("not a requirement !!\n", {})

    def test_the_real_script_fails_for_an_unmet_requirement(self) -> None:
        result = run_check("pip>=9999\n")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("pip", result.stdout)

    def test_the_real_script_passes_for_a_met_requirement(self) -> None:
        self.assertEqual(run_check("pip>=1\n").returncode, 0)

    def test_the_real_script_reports_unreadable_input(self) -> None:
        self.assertEqual(run_check("%%%\n").returncode, 2)

    def test_the_repository_requirements_are_satisfied_in_the_test_environment(self) -> None:
        text = (ROOT / "requirements.txt").read_text(encoding="utf-8")
        self.assertEqual(requirements_check.unsatisfied(text), [])


class PrepareSyncsStaleVersionsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        python = launch.python_path(self.root)
        python.parent.mkdir(parents=True)
        python.touch()

    def test_importable_but_outdated_environment_runs_pip_install(self) -> None:
        def fake(command, **kwargs):
            # import確認は成功(0)、版の確認は不足(1)
            return subprocess.CompletedProcess(
                command, 1 if "requirements_check.py" in str(command) else 0
            )

        with (
            mock.patch.object(launch, "run") as run,
            mock.patch.object(launch.subprocess, "run", side_effect=fake),
        ):
            launch.prepare(self.root, "engine")
        commands = [call.args[0] for call in run.call_args_list]
        self.assertEqual(commands[-1][-5:], ["-m", "pip", "install", "-r", "requirements.txt"])

    def test_up_to_date_environment_does_not_touch_the_network(self) -> None:
        with (
            mock.patch.object(launch, "run") as run,
            mock.patch.object(
                launch.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)
            ),
        ):
            launch.prepare(self.root, "engine")
        self.assertEqual(run.call_count, 1)
        self.assertEqual(run.call_args.args[0][-1], "--apply")


if __name__ == "__main__":
    unittest.main()
