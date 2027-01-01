import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

PROJECT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_DIR))

import engine_app
from engine.manifest_loader import load_project_manifest
from engine.process_launcher import ProcessLauncher


class EngineManifestTests(unittest.TestCase):
    def test_describe_mode_is_json_and_does_not_require_tkinter(self):
        output = io.StringIO()
        with patch.object(sys, "argv", ["engine_app.py", "--describe"]):
            with patch.dict(sys.modules, {"tkinter": None}):
                with redirect_stdout(output):
                    self.assertEqual(engine_app.main(), 0)
        payload = json.loads(output.getvalue())
        self.assertEqual(payload["project_type"], "standard")
        self.assertEqual(payload["entrypoint"], "game.py")
        self.assertEqual(payload["editors"][0]["id"], "character")
        self.assertEqual(payload["content"]["room"], "room.json")

    def test_validate_mode_does_not_require_tkinter(self):
        with patch.object(sys, "argv", ["engine_app.py", "--validate"]):
            with patch.dict(sys.modules, {"tkinter": None}):
                self.assertEqual(engine_app.main(), 0)

    def test_current_project_manifest_is_valid(self):
        manifest = load_project_manifest(PROJECT_DIR / "engine_project.json")
        self.assertEqual(manifest.name, "おばけの住処")
        self.assertEqual(manifest.project_type, "standard")
        self.assertEqual(manifest.entrypoint, PROJECT_DIR / "game.py")
        self.assertEqual(manifest.content_manifest, PROJECT_DIR / "game_content.json")
        self.assertEqual(
            [editor.id for editor in manifest.editors],
            ["character", "conversation_event", "object_room"],
        )
        self.assertEqual(manifest.content["characters"], PROJECT_DIR / "characters.json")
        self.assertEqual(manifest.content["room"], PROJECT_DIR / "room.json")
        self.assertEqual(manifest.content["placements"], PROJECT_DIR / "placed_objects.json")
        self.assertEqual(manifest.content["events"], PROJECT_DIR / "events.json")

    def test_manifest_rejects_paths_outside_project(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            manifest_path = root / "project.json"
            manifest_path.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "name": "test",
                        "entrypoint": "../outside.py",
                        "editors": [],
                        "content": {},
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "escapes"):
                load_project_manifest(manifest_path)

    def test_content_manifest_rejects_paths_outside_project(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            (root / "game.py").write_text("", encoding="utf-8")
            (root / "content.json").write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "content": {"characters": "../characters.json"},
                    }
                ),
                encoding="utf-8",
            )
            manifest_path = root / "project.json"
            manifest_path.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "name": "test",
                        "entrypoint": "game.py",
                        "editors": [],
                        "content_manifest": "content.json",
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "escapes"):
                load_project_manifest(manifest_path)

    def test_manifest_rejects_duplicate_editor_ids(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            (root / "game.py").write_text("", encoding="utf-8")
            (root / "editor.py").write_text("", encoding="utf-8")
            manifest_path = root / "project.json"
            editor = {"id": "same", "label": "editor", "script": "editor.py"}
            manifest_path.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "name": "test",
                        "entrypoint": "game.py",
                        "editors": [editor, editor],
                        "content": {},
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "Duplicate"):
                load_project_manifest(manifest_path)

    def test_manifest_rejects_empty_project_type(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            (root / "game.py").write_text("", encoding="utf-8")
            manifest_path = root / "project.json"
            manifest_path.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "name": "test",
                        "project_type": " ",
                        "entrypoint": "game.py",
                        "editors": [],
                        "content": {},
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "project_type"):
                load_project_manifest(manifest_path)

    def test_process_launcher_uses_project_python_and_root(self):
        manifest = load_project_manifest(PROJECT_DIR / "engine_project.json")
        launcher = ProcessLauncher(manifest)
        with patch("engine.process_launcher.subprocess.Popen") as popen:
            launcher.launch_editor("character")
        expected_python = Path(sys.executable)
        if expected_python.name.lower() == "pythonw.exe":
            expected_python = expected_python.with_name("python.exe")
        self.assertEqual(
            popen.call_args.args[0],
            [str(expected_python), str(PROJECT_DIR / "character_editor.py")],
        )
        self.assertEqual(popen.call_args.kwargs["cwd"], PROJECT_DIR)
        self.assertEqual(popen.call_args.kwargs["stderr"], subprocess.STDOUT)

    def test_unknown_editor_id_is_rejected(self):
        manifest = load_project_manifest(PROJECT_DIR / "engine_project.json")
        with self.assertRaises(KeyError):
            manifest.editor("missing")

    def test_main_reports_broken_project_manifest_without_traceback(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            broken = Path(temp_dir) / "engine_project.json"
            broken.write_text("{broken json", encoding="utf-8")
            stderr = io.StringIO()
            with patch.object(sys, "argv", ["engine_app.py", "--project", str(broken)]):
                with patch("sys.stderr", stderr):
                    code = engine_app.main()
            self.assertEqual(code, 1)
            message = stderr.getvalue()
            self.assertIn(str(broken), message)
            self.assertNotIn("Traceback", message)

    def test_main_reports_missing_project_manifest_without_traceback(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            missing = Path(temp_dir) / "missing.json"
            stderr = io.StringIO()
            with patch.object(sys, "argv", ["engine_app.py", "--project", str(missing)]):
                with patch("sys.stderr", stderr):
                    code = engine_app.main()
            self.assertEqual(code, 1)
            message = stderr.getvalue()
            self.assertIn(str(missing), message)
            self.assertNotIn("Traceback", message)


if __name__ == "__main__":
    unittest.main()
