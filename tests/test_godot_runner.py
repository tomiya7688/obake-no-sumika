"""CLI bridge contract; these tests do not require a Godot installation."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

import engine_app
from engine import godot_runner
from engine.project_creator import ProjectCreator
from tests.godot_support import create_godot_test_project
from tests.user_settings_support import ISOLATED_SETTINGS  # noqa: F401  利用者設定を一時フォルダーへ向ける

# Windows の既定の窓を出さないためのフラグ（他のOSでは0）。
if sys.platform == "win32":
    CREATE_NO_WINDOW = subprocess.CREATE_NO_WINDOW
else:
    CREATE_NO_WINDOW = 0


ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "engine_project.json"


class GodotRunnerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.executable = Path(self.temp.name) / "Godot with spaces.exe"
        self.executable.touch()

    # {
    #   "責務": "画面向けの日本語の文が種類ごとに変わり、CLI が使う英語の例外文は変わらないことを確かめる",
    #   "処理": "種類を指定した例外を作って describe_missing_godot を比べ、自動検出の例外文は従来どおりか確かめる",
    #   "引数": {},
    #   "戻り値": []
    # }
    def test_missing_godot_is_described_in_japanese_by_kind(self) -> None:
        auto = godot_runner.GodotNotFoundError("Godot 4 not found", kind="auto")
        self.assertEqual(
            godot_runner.describe_missing_godot(auto),
            "Godot 4 が見つかりません。エンジンのホームにある「Godot の場所」の「変更」で、実行ファイルを選んでください",
        )
        env = godot_runner.GodotNotFoundError("x", kind="env", path=self.executable)
        self.assertEqual(
            godot_runner.describe_missing_godot(env),
            f"環境変数 GODOT_BIN が指すファイルがありません: {self.executable}",
        )
        saved = godot_runner.GodotNotFoundError("x", kind="settings", path=self.executable)
        self.assertEqual(
            godot_runner.describe_missing_godot(saved),
            f"利用者設定の Godot が見つかりません: {self.executable}。エンジンのホームにある「自動検出に戻す」で直せます",
        )
        other = godot_runner.GodotNotFoundError("Godot executable does not exist", kind="arg")
        self.assertEqual(
            godot_runner.describe_missing_godot(other), "Godot executable does not exist"
        )

    def test_cli_message_for_missing_automatic_godot_stays_english(self) -> None:
        with (
            patch.dict(os.environ, {"PATH": self.temp.name}),
            patch.dict(os.environ, {}, clear=False),
        ):
            os.environ.pop("GODOT_BIN", None)
            with self.assertRaises(godot_runner.GodotNotFoundError) as caught:
                godot_runner.choose_godot(use_user_settings=False)
        self.assertEqual(caught.exception.kind, "auto")
        self.assertEqual(
            str(caught.exception), "Godot 4 not found; set GODOT_BIN or pass --godot-bin"
        )

    def test_explicit_executable_overrides_environment(self) -> None:
        with patch.dict(os.environ, {"GODOT_BIN": "missing.exe"}):
            self.assertEqual(godot_runner.resolve_godot(self.executable), self.executable.resolve())

    def test_environment_executable_is_used(self) -> None:
        with patch.dict(os.environ, {"GODOT_BIN": str(self.executable)}):
            self.assertEqual(godot_runner.resolve_godot(), self.executable.resolve())

    def test_invalid_environment_does_not_fall_back(self) -> None:
        with patch.dict(os.environ, {"GODOT_BIN": str(self.executable.parent / "missing.exe")}):
            with patch.object(godot_runner.shutil, "which") as which:
                with self.assertRaises(FileNotFoundError):
                    godot_runner.resolve_godot()
                which.assert_not_called()

    def test_empty_environment_is_an_error(self) -> None:
        with patch.dict(os.environ, {"GODOT_BIN": " "}):
            with self.assertRaisesRegex(ValueError, "non-empty"):
                godot_runner.resolve_godot()

    def test_directory_is_not_an_executable(self) -> None:
        with self.assertRaises(FileNotFoundError):
            godot_runner.resolve_godot(self.executable.parent)

    def test_path_discovery_supports_godot4(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            with patch.object(
                godot_runner.shutil, "which", side_effect=[None, str(self.executable)]
            ) as which:
                self.assertEqual(godot_runner.resolve_godot(), self.executable.resolve())
                self.assertEqual(which.call_count, 2)

    def test_missing_executable_gives_configuration_hint(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            with patch.object(godot_runner.shutil, "which", return_value=None):
                with self.assertRaisesRegex(FileNotFoundError, "--godot-bin"):
                    godot_runner.resolve_godot()

    # {
    #   "責務": {
    #     "test_version_probe_is_bounded_and_accepts_godot4": "Godot のバージョン確認が上限付きで、Godot 4 を受け入れることを検証する"
    #   },
    #   "処理": [
    #     "バージョン確認を実行する",
    #     "上限の時間と受け入れる版を確認する"
    #   ],
    #   "引数": {},
    #   "戻り値": []
    # }
    def test_version_probe_is_bounded_and_accepts_godot4(self) -> None:
        result = subprocess.CompletedProcess([], 0, "4.7.2.stable.official.hash\n", "")
        with patch.object(godot_runner.subprocess, "run", return_value=result) as run:
            godot_runner.verify_godot(self.executable)
        run.assert_called_once_with(
            [str(self.executable), "--version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            check=False,
            creationflags=CREATE_NO_WINDOW,
        )

    def test_failed_or_unsupported_probe_never_starts_game(self) -> None:
        for code, version, error in [
            (0, "3.6.stable", ""),
            (0, "not Godot", ""),
            (9, "4.7.2.stable", "probe failed"),
        ]:
            with self.subTest(code=code, version=version):
                result = subprocess.CompletedProcess([], code, version, error)
                with patch.object(godot_runner.subprocess, "run", return_value=result) as run:
                    with self.assertRaisesRegex(RuntimeError, "version check failed") as caught:
                        godot_runner.run_godot(MANIFEST, executable=self.executable)
                    self.assertIn(error, str(caught.exception))
                    self.assertEqual(run.call_count, 1)

    def test_probe_timeout_never_starts_game(self) -> None:
        with patch.object(
            godot_runner.subprocess, "run", side_effect=subprocess.TimeoutExpired([], 10)
        ) as run:
            with self.assertRaisesRegex(RuntimeError, "timed out"):
                godot_runner.run_godot(MANIFEST, executable=self.executable)
            self.assertEqual(run.call_count, 1)

    def test_selected_project_root_and_game_flags_are_separate(self) -> None:
        parent = Path(self.temp.name) / "folder with spaces"
        parent.mkdir()
        selected = create_godot_test_project(parent, "別の 住処")
        with patch.object(godot_runner, "verify_godot"):
            with patch.object(
                godot_runner.subprocess, "run", return_value=subprocess.CompletedProcess([], 7)
            ) as run:
                result = godot_runner.run_godot(
                    selected,
                    executable=self.executable,
                    headless=True,
                    test_frames=180,
                    seed=12345,
                )
        self.assertEqual(result, 7)
        run.assert_called_once_with(
            [
                str(self.executable.resolve()),
                "--path",
                str(ROOT / "godot"),
                "--headless",
                "--fixed-fps",
                "60",
                "--",
                "--content-root",
                str(selected.parent.resolve()),
                "--test-frames",
                "180",
                "--seed",
                "12345",
            ],
            cwd=selected.parent.resolve(),
            check=False,
        )

    def test_interactive_run_has_no_headless_or_fixed_frame_options(self) -> None:
        with patch.object(godot_runner, "verify_godot"):
            with patch.object(
                godot_runner.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)
            ) as run:
                self.assertEqual(godot_runner.run_godot(MANIFEST, executable=self.executable), 0)
        run.assert_called_once_with(
            [
                str(self.executable.resolve()),
                "--path",
                str(ROOT / "godot"),
                "--",
                "--content-root",
                str(ROOT),
            ],
            cwd=ROOT,
            check=False,
        )

    def test_preparation_does_not_start_game_and_returns_tuple_arguments(self) -> None:
        with (
            patch.object(godot_runner, "verify_godot") as verify,
            patch.object(godot_runner.subprocess, "run") as run,
        ):
            invocation = godot_runner.prepare_godot_invocation(MANIFEST, executable=self.executable)
        verify.assert_called_once_with(self.executable.resolve())
        run.assert_not_called()
        self.assertIsInstance(invocation.command, tuple)
        self.assertEqual(invocation.manifest.root, ROOT)
        self.assertEqual(invocation.command[-2:], ("--content-root", str(ROOT)))

    def test_synchronous_runner_uses_shared_preparation(self) -> None:
        invocation = godot_runner.GodotInvocation(
            ("godot", "--", "--content-root", str(ROOT)),
            godot_runner.load_project_manifest(MANIFEST),
        )
        with (
            patch.object(
                godot_runner, "prepare_godot_invocation", return_value=invocation
            ) as prepare,
            patch.object(
                godot_runner.subprocess, "run", return_value=subprocess.CompletedProcess([], 7)
            ) as run,
        ):
            self.assertEqual(
                godot_runner.run_godot(MANIFEST, executable=self.executable, test_frames=60), 7
            )
        prepare.assert_called_once_with(
            MANIFEST, executable=self.executable, headless=False, test_frames=60, seed=None
        )
        run.assert_called_once_with(list(invocation.command), cwd=ROOT, check=False)

    def test_invalid_simulation_options_stop_before_process_start(self) -> None:
        for options in (
            {"headless": True},
            {"test_frames": 0},
            {"test_frames": -1},
            {"test_frames": True},
            {"seed": True},
            {"seed": 2**63},
            {"seed": -(2**63) - 1},
        ):
            with self.subTest(options=options), patch.object(godot_runner.subprocess, "run") as run:
                with self.assertRaises(ValueError):
                    godot_runner.run_godot(MANIFEST, executable=self.executable, **options)
                run.assert_not_called()

    def test_special_project_is_rejected_before_process_start(self) -> None:
        with patch.object(godot_runner.subprocess, "run") as run:
            with self.assertRaisesRegex(ValueError, "standard"):
                godot_runner.run_godot(ROOT / "projects/obakeno_sumika_special/engine_project.json")
            run.assert_not_called()

    def test_noncanonical_manifest_is_not_silently_replaced(self) -> None:
        with patch.object(godot_runner.subprocess, "run") as run:
            with self.assertRaisesRegex(ValueError, "engine_project.json"):
                godot_runner.run_godot(ROOT / "other.json")
            run.assert_not_called()

    def test_missing_source_runtime_does_not_fall_back_to_python(self) -> None:
        with patch.object(godot_runner, "RUNTIME_ROOT", Path(self.temp.name)):
            with patch.object(godot_runner.subprocess, "run") as run:
                with self.assertRaisesRegex(FileNotFoundError, "runtime is missing"):
                    godot_runner.run_godot(MANIFEST)
                run.assert_not_called()

    def test_cli_requires_no_tk_or_python_game_import_and_returns_exit_code(self) -> None:
        argv = [
            "engine_app.py",
            "--playtest-godot",
            "--headless",
            "--test-frames",
            "60",
            "--seed",
            "4",
        ]
        with (
            patch.object(sys, "argv", argv),
            patch.dict(sys.modules, {"tkinter": None, "game": None}),
        ):
            with patch.object(godot_runner, "run_godot", return_value=7) as run:
                self.assertEqual(engine_app.main(), 7)
        run.assert_called_once_with(
            MANIFEST, executable=None, headless=True, test_frames=60, seed=4
        )

    def test_evaluation_log_is_passed_as_an_absolute_game_option(self) -> None:
        log = Path(self.temp.name) / "godot.jsonl"
        with patch.object(godot_runner, "verify_godot"):
            invocation = godot_runner.prepare_godot_invocation(
                MANIFEST,
                executable=self.executable,
                headless=True,
                test_frames=60,
                seed=1,
                evaluation_log=log,
            )
        # ゲーム用の引数は '--' の後ろに置き、ログの場所は絶対パスにする
        self.assertEqual(invocation.command[-2:], ("--evaluation-log", str(log.absolute())))
        self.assertLess(
            invocation.command.index("--"), invocation.command.index("--evaluation-log")
        )

    def test_relative_evaluation_log_becomes_absolute_before_godot_starts(self) -> None:
        with patch.object(godot_runner, "verify_godot"):
            invocation = godot_runner.prepare_godot_invocation(
                MANIFEST,
                executable=self.executable,
                evaluation_log=Path("relative.jsonl"),
            )
        self.assertEqual(invocation.command[-1], str(Path("relative.jsonl").absolute()))
        self.assertTrue(Path(invocation.command[-1]).is_absolute())

    def test_evaluation_log_needs_an_existing_folder_and_a_file_path(self) -> None:
        missing = Path(self.temp.name) / "no_such_folder" / "godot.jsonl"
        with patch.object(godot_runner, "verify_godot"):
            with self.assertRaisesRegex(ValueError, "親フォルダー"):
                godot_runner.prepare_godot_invocation(
                    MANIFEST, executable=self.executable, evaluation_log=missing
                )
            with self.assertRaisesRegex(ValueError, "ファイル"):
                godot_runner.prepare_godot_invocation(
                    MANIFEST, executable=self.executable, evaluation_log=Path(self.temp.name)
                )

    def test_run_godot_forwards_the_evaluation_log(self) -> None:
        log = Path(self.temp.name) / "godot.jsonl"
        with patch.object(godot_runner, "verify_godot"):
            with patch.object(
                godot_runner.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)
            ) as run:
                godot_runner.run_godot(
                    MANIFEST,
                    executable=self.executable,
                    headless=True,
                    test_frames=60,
                    evaluation_log=log,
                )
        self.assertIn(str(log.absolute()), run.call_args.args[0])

    def test_cli_forwards_the_evaluation_log_and_rejects_it_without_playtest(self) -> None:
        log = Path(self.temp.name) / "godot.jsonl"
        argv = [
            "engine_app.py",
            "--playtest-godot",
            "--headless",
            "--test-frames",
            "60",
            "--evaluation-log",
            str(log),
        ]
        with patch.object(sys, "argv", argv):
            with patch.object(godot_runner, "run_godot", return_value=0) as run:
                self.assertEqual(engine_app.main(), 0)
        self.assertEqual(run.call_args.kwargs["evaluation_log"], log)
        with patch.object(
            sys, "argv", ["engine_app.py", "--validate", "--evaluation-log", str(log)]
        ):
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as caught:
                engine_app.parse_args()
            self.assertEqual(caught.exception.code, 2)

    def test_cli_configuration_failure_is_visible_and_nonzero(self) -> None:
        error = io.StringIO()
        with patch.object(sys, "argv", ["engine_app.py", "--playtest-godot"]):
            with patch.object(
                godot_runner, "run_godot", side_effect=FileNotFoundError("missing Godot")
            ):
                with redirect_stderr(error):
                    self.assertEqual(engine_app.main(), 1)
        self.assertIn("Godot playtest failed: missing Godot", error.getvalue())

    def test_godot_options_are_not_silently_ignored_by_other_modes(self) -> None:
        for options in (
            ["--validate", "--headless"],
            ["--describe", "--seed", "0"],
            ["--godot-bin", "missing.exe"],
            ["--test-frames", "60"],
            ["--playtest-godot", "--validate"],
        ):
            with (
                self.subTest(options=options),
                patch.object(sys, "argv", ["engine_app.py", *options]),
            ):
                with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as caught:
                    engine_app.parse_args()
                self.assertEqual(caught.exception.code, 2)

    def test_supports_godot_runtime_accepts_main_project_and_rejects_templates(self) -> None:
        from engine.manifest_loader import load_project_manifest

        self.assertTrue(godot_runner.supports_godot_runtime(load_project_manifest(MANIFEST)))
        for template_id in ("observation", "minimal"):
            with self.subTest(template_id=template_id):
                project_path = ProjectCreator().create_project(
                    Path(self.temp.name) / template_id, template_id, template_id
                )
                manifest = load_project_manifest(project_path)
                self.assertFalse(godot_runner.supports_godot_runtime(manifest))
                with self.assertRaisesRegex(ValueError, "kadoka.*maru"):
                    godot_runner.prepare_godot_invocation(project_path)

    def test_character_ids_use_godot_edge_trimming(self) -> None:
        from engine.manifest_loader import load_project_manifest

        selected = create_godot_test_project(Path(self.temp.name), "別の住処")
        manifest = load_project_manifest(selected)
        path = manifest.content["characters"]
        data = json.loads(path.read_text(encoding="utf-8"))
        for raw_id, supported in ((" \tkadoka\r\n", True), ("\u00a0kadoka", False)):
            with self.subTest(raw_id=raw_id):
                data["characters"][0]["id"] = raw_id
                path.write_text(json.dumps(data), encoding="utf-8")
                self.assertEqual(godot_runner.supports_godot_runtime(manifest), supported)

    def test_non_utf8_character_file_is_rejected_before_probe(self) -> None:
        from engine.manifest_loader import load_project_manifest

        selected = create_godot_test_project(Path(self.temp.name), "別の住処")
        manifest = load_project_manifest(selected)
        manifest.content["characters"].write_bytes(b"\xff")
        self.assertFalse(godot_runner.supports_godot_runtime(manifest))
        with patch.object(godot_runner, "verify_godot") as verify:
            with self.assertRaisesRegex(ValueError, "kadoka.*maru"):
                godot_runner.prepare_godot_invocation(selected)
            verify.assert_not_called()


if __name__ == "__main__":
    unittest.main()
