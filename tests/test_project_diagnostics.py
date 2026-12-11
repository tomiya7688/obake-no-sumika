import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_DIR))

from engine.project_creator import ProjectCreator
from engine.project_diagnostics import (
    ERROR,
    WARNING,
    Diagnostic,
    diagnose_project,
    summarize,
    to_json,
)


def codes(diagnostics: list[Diagnostic]) -> list[str]:
    return [item.code for item in diagnostics]


class ProjectDiagnosticsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        # 観察ゲーム（キャラクター2体と会話つき）のテンプレートから、毎回新しく作る
        self.manifest = ProjectCreator().create_project(Path(self.temp.name), "診断", "observation")
        self.root = self.manifest.parent

    def read(self, name: str):
        return json.loads((self.root / name).read_text(encoding="utf-8"))

    def write(self, name: str, payload: object) -> None:
        (self.root / name).write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    def test_the_real_project_and_fresh_templates_have_no_problems(self) -> None:
        self.assertEqual(diagnose_project(PROJECT_DIR / "engine_project.json"), [])
        for template in ProjectCreator().list_templates():
            with tempfile.TemporaryDirectory() as directory:
                manifest = ProjectCreator().create_project(Path(directory), "t", template.id)
                self.assertEqual(diagnose_project(manifest), [], template.id)

    def test_unreadable_manifest_is_one_error_not_an_exception(self) -> None:
        for text in ("{oops", "[]", json.dumps({"schema_version": 9})):
            with self.subTest(text=text):
                (self.root / "engine_project.json").write_text(text, encoding="utf-8")
                result = diagnose_project(self.manifest)
                self.assertEqual(codes(result), ["manifest_invalid"])
                self.assertEqual(result[0].severity, ERROR)
        self.assertEqual(
            codes(diagnose_project(self.root / "no_such_project.json")), ["manifest_invalid"]
        )

    def test_missing_content_file_is_reported_with_the_missing_name(self) -> None:
        # マニフェストの読込が、存在しない内容のパスを先に拒否する。どのファイルかをメッセージに残す
        (self.root / "events.json").unlink()
        result = diagnose_project(self.manifest)
        self.assertEqual(codes(result), ["manifest_invalid"])
        self.assertEqual(result[0].severity, ERROR)
        self.assertIn("events.json", result[0].message)

    def test_broken_room_events_and_characters_are_errors_with_their_files(self) -> None:
        for name, code in (
            ("room.json", "room_invalid"),
            ("events.json", "events_invalid"),
            ("characters.json", "characters_invalid"),
        ):
            with self.subTest(file=name):
                original = (self.root / name).read_text(encoding="utf-8")
                self.write(name, {"schema_version": 99})
                result = [item for item in diagnose_project(self.manifest) if item.code == code]
                self.assertEqual([(item.severity, item.file) for item in result], [(ERROR, name)])
                (self.root / name).write_text(original, encoding="utf-8")

    def test_event_tag_without_a_placed_object_is_an_error(self) -> None:
        self.write(
            "events.json",
            {
                "schema_version": 1,
                "events": [{"id": "rain", "label": "雨", "required_tag": "umbrella"}],
            },
        )
        result = diagnose_project(self.manifest)
        self.assertIn("event_tag_missing", codes(result))
        item = next(item for item in result if item.code == "event_tag_missing")
        self.assertEqual((item.severity, item.file), (ERROR, "events.json"))
        self.assertIn("umbrella", item.message)

    def test_dropped_conversations_and_placements_are_warnings(self) -> None:
        self.write(
            "conversations.json",
            [
                {"steps": [{"type": "say", "speaker": "first", "text": "ok"}]},
                {"steps": [{"type": "dance"}]},
                7,
            ],
        )
        self.write(
            "placed_objects.json",
            {"objects": [{"id": "a", "image": "objects/none.png", "x": 1, "y": 1, "width": 10}]},
        )
        result = diagnose_project(self.manifest)
        self.assertEqual(sorted(set(codes(result))), ["conversation_dropped", "placement_dropped"])
        self.assertTrue(all(item.severity == WARNING for item in result))
        self.assertEqual(summarize(result), {"error": 0, "warning": 3, "info": 0})

    def test_conversation_using_a_tag_that_is_not_placed_is_a_warning(self) -> None:
        self.write(
            "conversations.json",
            [{"steps": [{"type": "take", "actor": "first", "tag": "ghost_item"}]}],
        )
        result = diagnose_project(self.manifest)
        self.assertEqual(codes(result), ["conversation_tag_missing"])
        self.assertIn("ghost_item", result[0].message)

    def test_diagnosis_never_changes_the_files(self) -> None:
        self.write("conversations.json", [{"steps": [{"type": "dance"}]}])
        before = {p.name: p.read_bytes() for p in self.root.glob("*.json")}
        diagnose_project(self.manifest)
        self.assertEqual({p.name: p.read_bytes() for p in self.root.glob("*.json")}, before)

    def test_json_output_has_counts_and_each_diagnostic(self) -> None:
        (self.root / "room.json").unlink()
        payload = json.loads(to_json(diagnose_project(self.manifest)))
        self.assertEqual(payload["counts"], {"error": 1, "warning": 0, "info": 0})
        self.assertEqual(set(payload["diagnostics"][0]), {"severity", "code", "message", "file"})

    def test_shutil_copy_of_the_real_project_is_clean_when_moved(self) -> None:
        # 作業ディレクトリや絶対パスに依存しないことを、別の場所へ写して確認する
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "copy"
            target.mkdir()
            for name in (
                "engine_project.json",
                "game.py",
                "game_content.json",
                "characters.json",
                "conversations.json",
                "events.json",
                "placed_objects.json",
                "room.json",
                "character_editor.py",
                "conversation_editor.py",
                "object_editor.py",
            ):
                shutil.copy(PROJECT_DIR / name, target / name)
            for folder in ("assets", "objects"):
                shutil.copytree(PROJECT_DIR / folder, target / folder)
            self.assertEqual(diagnose_project(target / "engine_project.json"), [])


if __name__ == "__main__":
    unittest.main()


class DiagnoseCommandTests(unittest.TestCase):
    # {
    #   "責務": "engine_app.py を子プロセスで実行し、診断コマンドの終了コードと出力を返す",
    #   "処理": "PATHを空にした最小環境で実行し、Windowsで必要なSYSTEMROOTがあれば引き継ぐ",
    #   "引数": {
    #     "args": "engine_app.py に渡すコマンドライン引数",
    #     "project": "--project に渡すマニフェストのパス。Noneなら渡さない"
    #   },
    #   "戻り値": "subprocess.CompletedProcess（stdout・stderrは文字列）"
    # }
    def run_cli(self, *args: str, project: Path | None = None):
        import subprocess

        command = [sys.executable, str(PROJECT_DIR / "engine_app.py"), *args]
        if project is not None:
            command += ["--project", str(project)]
        env = {"PYTHONIOENCODING": "utf-8", "PATH": ""}
        # Windowsでは SYSTEMROOT が無いと子のPythonが乱数初期化で落ちるため、あれば引き継ぐ
        if "SYSTEMROOT" in os.environ:
            env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
        return subprocess.run(
            command,
            cwd=tempfile.gettempdir(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=60,
            env=env,
        )

    def test_clean_project_exits_zero_with_a_summary(self):
        result = self.run_cli("--diagnose", project=PROJECT_DIR / "engine_project.json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "診断: error=0 warning=0 info=0")

    def test_error_exits_one_and_warning_alone_does_not(self):
        with tempfile.TemporaryDirectory() as directory:
            manifest = ProjectCreator().create_project(Path(directory), "x", "observation")
            (manifest.parent / "conversations.json").write_text(
                json.dumps([{"steps": [{"type": "dance"}]}]), encoding="utf-8"
            )
            warned = self.run_cli("--diagnose", project=manifest)
            self.assertEqual(warned.returncode, 0, warned.stderr)
            self.assertIn("[warning] conversation_dropped", warned.stdout)
            (manifest.parent / "room.json").write_text('{"schema_version": 9}', encoding="utf-8")
            failed = self.run_cli("--diagnose", "--json", project=manifest)
            self.assertEqual(failed.returncode, 1)
            self.assertEqual(json.loads(failed.stdout)["counts"]["error"], 1)

    def test_json_needs_diagnose_and_validate_output_is_unchanged(self):
        self.assertEqual(self.run_cli("--json").returncode, 2)
        result = self.run_cli("--validate", project=PROJECT_DIR / "engine_project.json")
        self.assertEqual(result.returncode, 0)
        self.assertTrue(result.stdout.startswith("OK: "))
        self.assertEqual(len(result.stdout.splitlines()), 1)
