"""spec/placement/placements_cases.json を、Python版の配置物の厳密検証とGodot版の検証で照合する。"""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from engine.placement_repository import PlacementRepository
from tests.godot_support import find_test_godot

ROOT = Path(__file__).resolve().parents[1]
CASES_PATH = ROOT / "spec/placement/placements_cases.json"
GODOT = find_test_godot()

# 共有ケースで拒否される（エディターの保存制限）が、Godotの実行時の検証は受け入れる入力。
# 実行時は、少し範囲外・端数のある配置を理由に起動を止めず、そのまま読む（spec/placement/placements.md）。
GODOT_ACCEPTS_ANYWAY = {
    "width_below_minimum",
    "width_above_maximum",
    "x_negative",
    "x_beyond_room_width",
    "y_beyond_room_height",
    "x_not_integer",
    "y_not_integer",
}


def load_suite() -> dict:
    suite = json.loads(CASES_PATH.read_text(encoding="utf-8"))
    assert suite["schema_version"] == 1
    return suite


class PortablePlacementContractTests(unittest.TestCase):
    def test_case_ids_are_unique_and_known_differences_are_real_cases(self) -> None:
        cases = load_suite()["cases"]
        ids = [case["id"] for case in cases]
        self.assertEqual(len(set(ids)), len(ids))
        by_id = {case["id"]: case for case in cases}
        for known in GODOT_ACCEPTS_ANYWAY:
            self.assertEqual(by_id[known]["status"], "rejected", known)

    def test_shared_cases_against_python_repository(self) -> None:
        suite = load_suite()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in suite["image_files"]:
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                (root / name).touch()
            path = root / "placed_objects.json"
            repository = PlacementRepository(root, path, tuple(suite["room_size"]))
            for case in suite["cases"]:
                with self.subTest(case=case["id"]):
                    path.write_text(json.dumps(case["input"], ensure_ascii=False), encoding="utf-8")
                    before = path.read_bytes()
                    # 厳密検証（読込時に捨てる項目の診断）が空なら受理
                    self.assertEqual(not repository.load_problems(), case["status"] == "accepted")
                    # エディターの保存は、配列があるときだけ試せる。結果は同じでなければならない
                    objects = (
                        case["input"].get("objects") if isinstance(case["input"], dict) else None
                    )
                    if isinstance(objects, list):
                        try:
                            repository.save_editable(objects)
                            saved = True
                        except ValueError:
                            saved = False
                        self.assertEqual(saved, case["status"] == "accepted")
                        path.write_bytes(before)
                    self.assertEqual(path.read_bytes(), before)


@unittest.skipUnless(GODOT, "Godot runtime unavailable; set GODOT_BIN")
class GodotPlacementContractTests(unittest.TestCase):
    def run_requests(self, requests: list[dict]) -> list[dict]:
        with tempfile.TemporaryDirectory(prefix="placement contract 日本語 ") as directory:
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
                    "res://tests/test_placement_contract.gd",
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
            self.assertIn(f"GODOT_PLACEMENT_TESTS cases={len(requests)}", output)
            self.assertEqual(path.read_bytes(), before)
            results = json.loads(report.read_text(encoding="utf-8"))
            self.assertEqual([r["id"] for r in results], [item["id"] for item in requests])
            return results

    def test_shared_cases_against_godot_validator_with_documented_differences(self) -> None:
        cases = load_suite()["cases"]
        results = self.run_requests([{"id": c["id"], "document": c["input"]} for c in cases])
        for case, result in zip(cases, results):
            with self.subTest(case=case["id"]):
                expected = case["status"] == "accepted" or case["id"] in GODOT_ACCEPTS_ANYWAY
                self.assertEqual(result["accepted"], expected, result["error"])
                if not result["accepted"]:
                    self.assertNotEqual(result["error"], "")


if __name__ == "__main__":
    unittest.main()
