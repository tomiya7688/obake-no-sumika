"""spec/conversation/conversations_cases.json を ConversationRepository の実挙動で検証する。"""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any

from engine.conversation_repository import ConversationRepository
from tests.godot_support import find_test_godot

ROOT = Path(__file__).resolve().parents[1]
CASES_PATH = ROOT / "spec/conversation/conversations_cases.json"
GODOT = find_test_godot()

# Godot版のデッキ読込（godot/scripts/conversation_deck.gd）が、共有ケースの各入力に返す結果。
# Godotは「実行時に部分実行しない」設計のため、寛容読込ではなく厳密に近く、最初の不正でデッキ全体を拒否する。
# 契約（spec/conversation/conversations.md）と違う箇所は、理由とともに「差」として明示する。
GODOT_ACCEPTED_SAY_DEFAULT = [
    {"weight": 1, "steps": [{"type": "say", "speaker": "kadoka", "text": "こんにちは 世界"}]}
]
GODOT_EXPECTED: dict[str, dict[str, Any]] = {
    # 差: 既定の話者が固定の kadoka（契約は、プロジェクトが与える許可IDの先頭）
    "say_defaults_and_whitespace": {
        "status": "accepted",
        "cards": GODOT_ACCEPTED_SAY_DEFAULT,
        "skipped": 0,
    },
    # 差: rain は Godotに未実装のイベントなので、会話カードごと除外する
    "all_step_types": {"status": "accepted", "cards": [], "skipped": 1},
    # 差: 範囲外の weight は丸めずに拒否する（契約は 1〜999 に制限）
    "weight_clamped": {"status": "rejected"},
    "invalid_weight_tolerated_but_strict_rejected": {"status": "rejected"},
    "invalid_steps_dropped": {"status": "rejected"},
    "conversation_without_valid_steps_dropped": {"status": "rejected"},
    # 差: 未実装イベント rain を含むため、会話カードごと除外する
    "legacy_format_accepted_in_both_modes": {"status": "accepted", "cards": [], "skipped": 1},
    # 差: 旧形式の不正なイベントを無視せず、不明なイベントIDとして拒否する
    "legacy_invalid_event_ignored_but_valid_speech_kept": {"status": "rejected"},
    "legacy_without_speech_dropped": {"status": "rejected"},
    "top_level_not_array": {"status": "rejected"},
    # 差: 空の配列を拒否せず、カード0件として受け入れる（契約の厳密検証は拒否）
    "empty_array": {"status": "accepted", "cards": [], "skipped": 0},
}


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
                    # 厳密検証: エディター保存時（配列は保存可否、配列以外は診断）
                    if isinstance(case["input"], list):
                        try:
                            repository.save_editable(case["input"])
                            strict_ok = True
                        except ValueError:
                            strict_ok = False
                    else:
                        strict_ok = not repository.load_problems()
                    self.assertEqual(strict_ok, case["strict_ok"])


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
            self.assertEqual(
                [result["id"] for result in results], [item["id"] for item in requests]
            )
            return results

    def catalog(self, suite: dict, event_ids: list[str] | None = None) -> dict:
        return {event: {"terminal": False} for event in (event_ids or suite["event_ids"])}

    def test_shared_cases_against_godot_adapter_with_documented_differences(self) -> None:
        suite = json.loads(CASES_PATH.read_text(encoding="utf-8"))
        self.assertEqual(
            {case["id"] for case in suite["cases"]},
            set(GODOT_EXPECTED),
            "共有ケースを足したら、Godotの期待（差の有無）も決める",
        )
        requests = [
            {"id": case["id"], "document": case["input"], "catalog": self.catalog(suite)}
            for case in suite["cases"]
        ]
        results = {result["id"]: result for result in self.run_requests(requests)}
        for case in suite["cases"]:
            with self.subTest(case=case["id"]):
                expected, actual = GODOT_EXPECTED[case["id"]], results[case["id"]]
                if expected["status"] == "rejected":
                    self.assertNotEqual(actual["error"], "")
                    self.assertEqual((actual["cards"], actual["skipped"]), ([], 0))
                else:
                    self.assertEqual(actual["error"], "")
                    self.assertEqual(actual["cards"], expected["cards"])
                    self.assertEqual(actual["skipped"], expected["skipped"])

    def test_godot_rejects_everything_the_strict_editor_rejects_except_the_empty_deck(self) -> None:
        # 厳密検証（エディター保存）で拒否する入力は、Godotも読み込まない。空配列だけが既知の差。
        suite = json.loads(CASES_PATH.read_text(encoding="utf-8"))
        results = {
            result["id"]: result
            for result in self.run_requests(
                [
                    {"id": case["id"], "document": case["input"], "catalog": self.catalog(suite)}
                    for case in suite["cases"]
                ]
            )
        }
        for case in suite["cases"]:
            if case["strict_ok"]:
                continue
            with self.subTest(case=case["id"]):
                accepted = results[case["id"]]["error"] == ""
                self.assertEqual(accepted, case["id"] == "empty_array")

    def test_normalisation_matches_the_contract_where_the_cast_and_events_agree(self) -> None:
        # rain をGodotが実装する water_bath に置き換え、段階の正規化（タグの整形・既定値）を確かめる。
        suite = json.loads(CASES_PATH.read_text(encoding="utf-8"))
        by_id = {case["id"]: case for case in suite["cases"]}
        swapped = json.loads(
            json.dumps(by_id["all_step_types"]["input"]).replace("rain", "water_bath")
        )
        legacy = json.loads(
            json.dumps(by_id["legacy_format_accepted_in_both_modes"]["input"]).replace(
                "rain", "water_bath"
            )
        )
        catalog = self.catalog(suite, ["water_bath"])
        results = self.run_requests(
            [
                {"id": "all_step_types", "document": swapped, "catalog": catalog},
                {"id": "legacy", "document": legacy, "catalog": catalog},
            ]
        )
        self.assertEqual(results[0]["error"], "")
        self.assertEqual(
            results[0]["cards"],
            [
                {
                    "weight": 3,
                    "steps": [
                        {"type": "say", "speaker": "kadoka", "text": "やあ"},
                        {"type": "move", "actor": "maru", "tag": "sofa"},
                        {"type": "take", "actor": "kadoka", "tag": "cup"},
                        # 差: actor 省略時は kadoka（契約は許可IDの先頭 = このケースでは maru）
                        {"type": "put", "actor": "kadoka", "tag": "table"},
                        {"type": "event", "event": "water_bath"},
                    ],
                }
            ],
        )
        self.assertEqual(results[1]["error"], "")
        # 差: 旧形式の話者の順序は kadoka → maru 固定（契約は speaker_ids の順 = maru → kadoka）
        self.assertEqual(
            results[1]["cards"],
            [
                {
                    "weight": 2,
                    "steps": [
                        {"type": "say", "speaker": "kadoka", "text": "うん"},
                        {"type": "say", "speaker": "maru", "text": "ねえ"},
                        {"type": "event", "event": "water_bath"},
                    ],
                }
            ],
        )


if __name__ == "__main__":
    unittest.main()
