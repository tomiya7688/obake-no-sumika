import json
import py_compile
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_DIR))

from engine.character_repository import CharacterRepository
from engine.conversation_repository import ConversationRepository
from engine.event_repository import EventRepository
from engine.manifest_loader import load_project_manifest
from engine.placement_repository import PlacementRepository
from engine.project_creator import STARTER_GAME, ProjectCreator, TemplateError, load_template
from engine.room_repository import RoomRepository


def load_starter_namespace() -> dict:
    stub = types.ModuleType("pygame")
    previous = sys.modules.get("pygame")
    sys.modules["pygame"] = stub
    try:
        namespace = {"__name__": "starter_test", "__file__": str(PROJECT_DIR / "game.py")}
        exec(compile(STARTER_GAME, "starter_game.py", "exec"), namespace)
    finally:
        if previous is None:
            del sys.modules["pygame"]
        else:
            sys.modules["pygame"] = previous
    return namespace


class StarterBounceTests(unittest.TestCase):
    def test_large_dt_never_leaves_the_walls(self):
        bounce = load_starter_namespace()["bounce"]
        for dt in (0.016, 0.5, 5.0, 100.0):
            for x, vx in ((880.0, 80.0), (920.0, 80.0), (40.0, -80.0), (500.0, 80.0)):
                nx, nv = bounce(x, vx, dt, 960)
                self.assertTrue(40 <= nx <= 920, (dt, x, vx, nx))
                nx2, _ = bounce(nx, nv, 0.016, 960)
                self.assertTrue(40 <= nx2 <= 920)

    def test_direction_points_inward_after_hitting_a_wall(self):
        bounce = load_starter_namespace()["bounce"]
        self.assertLess(bounce(915.0, 80.0, 0.1, 960)[1], 0)
        self.assertGreater(bounce(45.0, -80.0, 0.1, 960)[1], 0)

    def test_exactly_reaching_a_wall_also_turns_inward(self):
        bounce = load_starter_namespace()["bounce"]
        self.assertEqual(bounce(912.0, 80.0, 0.1, 960), (920.0, -80.0))
        self.assertEqual(bounce(48.0, -80.0, 0.1, 960), (40.0, 80.0))


class ProjectCreatorTests(unittest.TestCase):
    def test_created_project_validates_and_contains_starter_data(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            manifest_path = ProjectCreator().create_project(Path(temp_dir), "test project")
            manifest = load_project_manifest(manifest_path)

            self.assertEqual(manifest.name, "test project")
            self.assertEqual(manifest.project_type, "standard")
            self.assertEqual(manifest.root, Path(temp_dir).resolve() / "test project")
            self.assertEqual(manifest.content_manifest, manifest.root / "game_content.json")
            self.assertEqual(manifest.editors, ())
            self.assertEqual(manifest.entrypoint, manifest.root / "game.py")
            self.assertEqual(manifest.content["characters"], manifest.root / "characters.json")

            room = RoomRepository(manifest.content["room"]).load()
            self.assertEqual((room.width, room.height), (960, 540))
            characters = CharacterRepository(
                manifest.root,
                manifest.content["characters"],
                (room.width, room.height),
            ).load()
            self.assertEqual([character.id for character in characters], ["player"])
            events = EventRepository(manifest.content["events"]).load()
            conversations = ConversationRepository(
                manifest.content["conversations"],
                ("player",),
                ("player", "both"),
                tuple(event.id for event in events),
            ).load()
            placements = PlacementRepository(
                manifest.root,
                manifest.content["placements"],
                (room.width, room.height),
            ).load()
            self.assertEqual(len(conversations), 1)
            self.assertEqual(placements, ())
            py_compile.compile(str(manifest.entrypoint), doraise=True)

    def test_project_name_is_sanitized_for_folder_name(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            manifest_path = ProjectCreator().create_project(Path(temp_dir), "a:b?c")

            self.assertEqual(manifest_path.parent.name, "a_b_c")
            manifest = load_project_manifest(manifest_path)
            self.assertEqual(manifest.name, "a:b?c")

    def test_existing_project_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            parent = Path(temp_dir)
            ProjectCreator().create_project(parent, "same")

            with self.assertRaises(FileExistsError):
                ProjectCreator().create_project(parent, "same")

    def validate_created(self, manifest_path: Path) -> tuple[list[str], int]:
        """作成直後のプロジェクトを通常の検証にかけ、キャラクターIDと会話数を返す。"""
        manifest = load_project_manifest(manifest_path)
        room = RoomRepository(manifest.content["room"]).load()
        size = (room.width, room.height)
        characters = CharacterRepository(manifest.root, manifest.content["characters"], size).load()
        ids = tuple(character.id for character in characters)
        events = EventRepository(manifest.content["events"]).load()
        conversations = ConversationRepository(
            manifest.content["conversations"],
            ids,
            (*ids, "both"),
            tuple(event.id for event in events),
        ).load()
        PlacementRepository(manifest.root, manifest.content["placements"], size).load()
        py_compile.compile(str(manifest.entrypoint), doraise=True)
        return list(ids), len(conversations)

    def test_every_bundled_template_creates_a_valid_project(self):
        templates = ProjectCreator().list_templates()
        self.assertGreaterEqual(len(templates), 2)
        self.assertEqual(
            {template.id for template in templates} >= {"minimal", "observation"}, True
        )
        for template in templates:
            with self.subTest(template=template.id), tempfile.TemporaryDirectory() as temp_dir:
                path = ProjectCreator().create_project(Path(temp_dir), "t", template.id)
                ids, count = self.validate_created(path)
                self.assertTrue(ids)
                self.assertGreaterEqual(count, 1)

    def test_templates_differ_and_default_is_minimal(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            default = ProjectCreator().create_project(Path(temp_dir), "a")
            other = ProjectCreator().create_project(Path(temp_dir), "b", "observation")
            self.assertEqual(self.validate_created(default)[0], ["player"])
            self.assertEqual(self.validate_created(other)[0], ["first", "second"])

    def test_project_name_with_quotes_keeps_json_valid(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = ProjectCreator().create_project(Path(temp_dir), 'He said "hi"\\')
            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["name"], 'He said "hi"\\')

    def test_unknown_template_is_rejected_without_creating_anything(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with self.assertRaises(TemplateError):
                ProjectCreator().create_project(Path(temp_dir), "x", "missing")
            self.assertEqual(list(Path(temp_dir).iterdir()), [])

    def test_template_failing_validation_leaves_no_project(self):
        # 作成直後の診断がエラーを返したら、フォルダーを残さず TemplateError にする
        with tempfile.TemporaryDirectory() as temp_dir:
            copy = Path(temp_dir) / "templates"
            shutil.copytree(ProjectCreator().templates_dir, copy)
            shutil.copytree(copy / "minimal", copy / "broken")
            definition = json.loads((copy / "broken" / "template.json").read_text("utf-8"))
            definition["id"] = "broken"
            (copy / "broken" / "template.json").write_text(json.dumps(definition), "utf-8")
            (copy / "broken" / "files" / "characters.json").unlink()
            out = Path(temp_dir) / "out"
            out.mkdir()
            with self.assertRaises(TemplateError):
                ProjectCreator(copy).create_project(out, "p", "broken")
            self.assertEqual(list(out.iterdir()), [])

    def test_new_template_needs_no_code_change(self):
        # テンプレートのフォルダーを足すだけで選べるようになる
        with tempfile.TemporaryDirectory() as temp_dir:
            copy = Path(temp_dir) / "templates"
            shutil.copytree(ProjectCreator().templates_dir, copy)
            shutil.copytree(copy / "minimal", copy / "custom")
            definition = json.loads((copy / "custom" / "template.json").read_text("utf-8"))
            definition["id"] = "custom"
            (copy / "custom" / "template.json").write_text(json.dumps(definition), "utf-8")
            creator = ProjectCreator(copy)
            self.assertIn("custom", [t.id for t in creator.list_templates()])
            path = creator.create_project(Path(temp_dir), "p", "custom")
            self.validate_created(path)

    def test_broken_template_definitions_are_rejected(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "broken"
            (root / "files").mkdir(parents=True)
            base = {
                "schema_version": 1,
                "id": "broken",
                "label": "x",
                "description": "x",
                "runtime": "python-pygame",
            }
            cases = {
                "schema": {**base, "schema_version": 99},
                "id mismatch": {**base, "id": "other"},
                "missing label": {k: v for k, v in base.items() if k != "label"},
                "escaping path": {**base, "directories": ["../out"]},
                "missing text file": {**base, "text_files": ["nope.json"]},
            }
            for label, definition in cases.items():
                with self.subTest(case=label):
                    (root / "template.json").write_text(json.dumps(definition), "utf-8")
                    with self.assertRaises(TemplateError):
                        load_template(root)


if __name__ == "__main__":
    unittest.main()
