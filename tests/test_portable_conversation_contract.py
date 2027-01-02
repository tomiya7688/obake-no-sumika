"""spec/conversation/conversations_cases.json を ConversationRepository の実挙動で検証する。"""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from engine.conversation_repository import ConversationRepository
from tests.godot_support import find_test_godot

ROOT = Path(__file__).resolve().parents[1]
CASES_PATH = ROOT / "spec/conversation/conversations_cases.json"
GODOT = find_test_godot()


class PortableConversationContractTests(unittest.TestCase):
    def test_shared_cases_against_python_repository(self) -> None:
        suite = json.loads(CASES_PATH.read_text(encoding="utf-8"))
        self.assertEqual(suite["schema_version"], 1)
        self.assertEqual(len({case["id"] for case in suite["cases"]}), len(suite["cases"]))
        with tempfile.TemporaryDirectory() as directory:
            data_path = Path(directory) / "conversations.json"
            repository = ConversationRepository(
                data_path,
                tuple(suite["speaker_ids"]),
                tuple(suite["actor_ids"]),
                tuple(suite["event_ids"]),
            )
            for case in suite["cases"]:
                with self.subTest(case=case["id"]):
                    data_path.write_text(
                        json.dumps(case["input"], ensure_ascii=False), encoding="utf-8"
                    )
                    # 寛容読込: ゲーム実行時と同じ正規化結果
                    self.assertEqual(repository.load_editable(), case["loaded"])
                    # 最上位が配列でない入力は、保存APIの引数にせず読込診断で検証する。
                    if not isinstance(case["input"], list):
                        self.assertEqual(not repository.load_problems(), case["strict_ok"])
                        continue

                    # 既存デッキと異なるデータを保存し、受理時に実際に置換されたことを確認する。
                    data_path.write_text(
                        '[{"weight":1,"steps":[{"type":"say","speaker":"maru","text":"before"}]}]',
                        encoding="utf-8",
                    )
                    before = data_path.read_bytes()
                    if not case["strict_ok"]:
                        with self.assertRaises(ValueError):
                            repository.save_editable(case["input"])
                        self.assertEqual(data_path.read_bytes(), before)
                        self.assertEqual(list(data_path.parent.iterdir()), [data_path])
                        continue

                    repository.save_editable(case["input"])
                    saved = json.loads(data_path.read_text(encoding="utf-8"))
                    self.assertEqual(saved, case["loaded"])
                    # Pythonの数値比較では2と2.0が等しいため、保存時の整数表記も別途確認する。
                    for item, expected in zip(saved, case["loaded"]):
                        self.assertIs(type(item["weight"]), type(expected["weight"]))
                    self.assertEqual(repository.load_editable(), case["loaded"])
                    self.assertEqual(repository.load_problems(), [])
                    repository.save_editable(repository.load_editable())
                    self.assertEqual(
                        json.loads(data_path.read_text(encoding="utf-8")), case["loaded"]
                    )


@unittest.skipUnless(GODOT, "Godot runtime unavailable; set GODOT_BIN")
class GodotConversationContractTests(unittest.TestCase):
    def run_requests(self, requests: list[dict]) -> list[dict]:
        with tempfile.TemporaryDirectory(prefix="conversation contract 日本語 ") as directory:
            root = Path(directory)
            path, report = root / "requests.json", root / "report.json"
            path.write_text(json.dumps(requests, ensure_ascii=False), encoding="utf-8")
            before = path.read_bytes()
            process = subprocess.run(
                [
                    str(GODOT),
                    "--headless",
                    "--path",
                    str(ROOT / "godot"),
                    "--script",
                    "res://tests/test_conversation_contract.gd",
                    "--",
                    str(path),
                    str(report),
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=60,
            )
            output = process.stdout + process.stderr
            self.assertEqual(process.returncode, 0, output)
            self.assertNotIn("SCRIPT ERROR:", output)
            self.assertNotIn("\nERROR:", output)
            self.assertIn(f"GODOT_CONVERSATION_TESTS cases={len(requests)}", output)
            self.assertEqual(path.read_bytes(), before)
            results = json.loads(report.read_text(encoding="utf-8"))
            self.assertEqual([r["id"] for r in results], [item["id"] for item in requests])
            return results

    def request(self, suite: dict, case_id: str, document: object, events: list[str]) -> dict:
        return {
            "id": case_id,
            "document": document,
            "catalog": {event: {"terminal": False} for event in events},
            "speaker_ids": suite["speaker_ids"],
            "actor_ids": suite["actor_ids"],
        }

    def test_godot_normalises_every_shared_case_exactly_like_python(self) -> None:
        # Godotの読込は、Pythonの寛容読込（ゲーム実行時）と同じ正規化結果になる
        suite = json.loads(CASES_PATH.read_text(encoding="utf-8"))
        requests = [
            self.request(suite, case["id"], case["input"], suite["event_ids"])
            for case in suite["cases"]
        ]
        results = self.run_requests(requests)
        for case, result in zip(suite["cases"], results):
            with self.subTest(case=case["id"]):
                self.assertEqual(result["error"], "")
                self.assertEqual(result["normalized"], case["loaded"])

    def test_events_the_godot_runtime_does_not_implement_exclude_the_whole_card(self) -> None:
        # 契約では受理される rain も、Godotに実装がなければ会話ごと実行しない（正規化結果には残る）
        suite = json.loads(CASES_PATH.read_text(encoding="utf-8"))
        by_id = {case["id"]: case for case in suite["cases"]}
        results = self.run_requests(
            [
                self.request(
                    suite, "all_step_types", by_id["all_step_types"]["input"], suite["event_ids"]
                ),
                self.request(
                    suite,
                    "say_only",
                    by_id["say_defaults_and_whitespace"]["input"],
                    suite["event_ids"],
                ),
            ]
        )
        self.assertEqual(results[0]["normalized"], by_id["all_step_types"]["loaded"])
        self.assertEqual((results[0]["cards"], results[0]["skipped"]), ([], 1))
        self.assertEqual(len(results[1]["cards"]), 1)
        self.assertEqual(results[1]["skipped"], 0)


if __name__ == "__main__":
    unittest.main()
