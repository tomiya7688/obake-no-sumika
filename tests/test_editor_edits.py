import json
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_DIR))

from engine.diagnostic_editor import editor_id_for_diagnostic
from engine.manifest_loader import load_project_manifest
from engine.project_creator import ProjectCreator
from engine.project_diagnostics import ERROR, WARNING, Diagnostic


class EditsManifestTests(unittest.TestCase):
    """エディターの任意項目 edits の読込と、不正な値の拒否を確かめる。"""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.manifest_path = ProjectCreator().create_project(
            Path(self.temp.name), "編集", "observation"
        )
        self.raw = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        # 作成直後のプロジェクトにはエディターが無いので、実在するスクリプトを1つ足す
        (self.manifest_path.parent / "editor.py").write_text("", encoding="utf-8")
        self.raw["editors"] = [{"id": "edit", "label": "編集", "script": "editor.py"}]
        self.write_raw()

    def write_raw(self):
        self.manifest_path.write_text(json.dumps(self.raw, ensure_ascii=False), encoding="utf-8")

    def load_with_first_editor_edits(self, value):
        """最初のエディターに edits を入れて書き直し、読み込む。"""
        self.raw["editors"][0]["edits"] = value
        self.write_raw()
        return load_project_manifest(self.manifest_path)

    def test_the_real_project_declares_what_each_editor_can_edit(self):
        manifest = load_project_manifest(PROJECT_DIR / "engine_project.json")
        self.assertEqual(manifest.editor("character").edits, ("characters",))
        self.assertEqual(manifest.editor("conversation_event").edits, ("conversations", "events"))
        self.assertEqual(manifest.editor("object_room").edits, ("room", "placements"))

    def test_omitted_edits_loads_as_an_empty_tuple(self):
        manifest = load_project_manifest(self.manifest_path)
        self.assertTrue(manifest.editors)
        for editor in manifest.editors:
            self.assertEqual(editor.edits, ())

    def test_edits_are_read_as_stripped_strings_in_order(self):
        manifest = self.load_with_first_editor_edits([" events ", "conversations"])
        self.assertEqual(manifest.editors[0].edits, ("events", "conversations"))

    def test_edits_that_are_not_a_list_are_a_manifest_error(self):
        with self.assertRaises(ValueError):
            self.load_with_first_editor_edits("events")

    def test_edits_items_must_be_non_empty_strings(self):
        for value in ([""], ["  "], [1], [None], [["events"]]):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    self.load_with_first_editor_edits(value)


class DiagnosticEditorMatchTests(unittest.TestCase):
    """診断のファイルから、直せるエディターのIDを画面なしで求める。"""

    def setUp(self):
        self.manifest = load_project_manifest(PROJECT_DIR / "engine_project.json")

    def match(self, file, severity=ERROR, code="x"):
        return editor_id_for_diagnostic(self.manifest, Diagnostic(severity, code, "m", file))

    def test_events_and_conversations_go_to_the_conversation_event_editor(self):
        self.assertEqual(self.match("events.json", code="event_tag_missing"), "conversation_event")
        self.assertEqual(
            self.match("conversations.json", WARNING, "conversation_dropped"), "conversation_event"
        )

    def test_room_and_placements_go_to_the_object_room_editor(self):
        self.assertEqual(self.match("room.json", code="room_invalid"), "object_room")
        self.assertEqual(
            self.match("placed_objects.json", WARNING, "placement_dropped"), "object_room"
        )

    def test_characters_go_to_the_character_editor(self):
        self.assertEqual(self.match("characters.json", code="characters_invalid"), "character")

    def test_a_file_without_an_editor_or_no_file_has_no_match(self):
        self.assertIsNone(self.match("engine_project.json", code="manifest_invalid"))
        self.assertIsNone(self.match("", code="x"))
        self.assertIsNone(self.match("assets/missing.png", code="x"))

    def test_manifest_invalid_has_no_editor_even_when_its_file_is_edited(self):
        # 読めないマニフェストは、エディターで直せる内容ではないので、編集対象のファイルでも対応なし
        self.assertIsNone(self.match("events.json", code="manifest_invalid"))

    def test_the_match_uses_the_manifest_content_not_the_file_name_alone(self):
        # 同じ名前でも、プロジェクトルートの外にある場合は一致させない
        self.assertIsNone(self.match("../events.json", code="x"))


if __name__ == "__main__":
    unittest.main()
