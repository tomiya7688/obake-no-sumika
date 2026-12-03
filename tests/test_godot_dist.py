"""Godot版（Linux）の配布 zip: 組み立ての規則と、実際の書き出し・起動を確認する。"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "release"))

import build_godot_dist  # noqa: E402
from build_release import DEFAULT_MANIFEST, load_manifest, read_version  # noqa: E402

from tests.godot_support import find_test_godot  # noqa: E402

GODOT = find_test_godot()


def has_export_templates() -> bool:
    """Linux用のエクスポートテンプレート（Godotと同じ版）が入っているか。"""
    if not GODOT:
        return False
    version = subprocess.run(
        [str(GODOT), "--version"], capture_output=True, text=True, timeout=30
    ).stdout.strip()
    # 例: 4.7.2.stable.official.ed1daf0bf -> 4.7.2.stable
    short = ".".join(version.split(".")[:4]) if version else ""
    base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share"))
    return (base / "godot" / "export_templates" / short / "linux_release.x86_64").is_file()


class GodotDistRuleTests(unittest.TestCase):
    def test_manifest_points_at_the_exported_executable_and_has_no_editors(self) -> None:
        source = json.loads((ROOT / "engine_project.json").read_text(encoding="utf-8"))
        manifest = build_godot_dist.godot_manifest(source, "ObakeNoSumika.x86_64")
        self.assertEqual(manifest["entrypoint"], "ObakeNoSumika.x86_64")
        self.assertEqual(manifest["editors"], [])
        for key in ("schema_version", "name", "project_type", "content_manifest"):
            self.assertEqual(manifest[key], source[key])
        self.assertNotEqual(source["entrypoint"], manifest["entrypoint"])  # 元は変えない

    def test_manifest_lists_only_shared_data_and_no_python(self) -> None:
        spec = load_manifest(DEFAULT_MANIFEST)["godot_linux"]
        for entry in spec["include"]:
            self.assertFalse(entry.endswith(".py"), entry)
        for required in ("room.json", "characters.json", "conversations.json", "events.json"):
            self.assertIn(required, spec["include"])
        self.assertEqual(spec["preset"], "Linux x86_64")

    def test_export_preset_exists_and_excludes_tests(self) -> None:
        preset = (ROOT / "godot" / "export_presets.cfg").read_text(encoding="utf-8")
        self.assertIn('name="Linux x86_64"', preset)
        self.assertIn('exclude_filter="tests/*"', preset)

    def test_every_godot_script_has_a_committed_uid(self) -> None:
        # .uid が無いと、環境ごとに別のIDが作られ、配布物が再現できなくなる
        missing = [
            path.relative_to(ROOT).as_posix()
            for path in (ROOT / "godot").rglob("*.gd")
            if not path.with_name(path.name + ".uid").is_file()
        ]
        self.assertEqual(missing, [])


@unittest.skipUnless(has_export_templates(), "Godot or its Linux export templates unavailable")
class GodotDistBuildTests(unittest.TestCase):
    def build(self, directory: str) -> Path:
        return build_godot_dist.build_godot_dist(ROOT, DEFAULT_MANIFEST, GODOT, Path(directory))

    def test_build_is_reproducible_and_runs_from_the_extracted_folder(self) -> None:
        with tempfile.TemporaryDirectory() as first, tempfile.TemporaryDirectory() as second:
            one, two = self.build(first), self.build(second)
            self.assertEqual(one.read_bytes(), two.read_bytes())
            prefix = f"obake-no-sumika-godot-linux-v{read_version(ROOT)}"
            with zipfile.ZipFile(one) as archive:
                names = archive.namelist()
                self.assertTrue(all(name.startswith(prefix + "/") for name in names))
                self.assertFalse([name for name in names if name.endswith(".py")])
                info = archive.getinfo(f"{prefix}/ObakeNoSumika.x86_64")
                self.assertTrue((info.external_attr >> 16) & 0o111, "実行ファイルに実行権限が必要")
                self.assertTrue(
                    all(item.date_time == (1980, 1, 1, 0, 0, 0) for item in archive.infolist())
                )
                archive.extractall(first)
            folder = Path(first) / prefix
            # 実行ファイルに実行権限を付けて、展開しただけの状態で起動する
            os.chmod(folder / "ObakeNoSumika.x86_64", 0o755)
            result = subprocess.run(
                [
                    str(folder / "ObakeNoSumika.x86_64"),
                    "--headless",
                    "--fixed-fps",
                    "60",
                    "--",
                    "--test-frames",
                    "120",
                    "--seed",
                    "1",
                ],
                cwd=folder,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
            )
            output = result.stdout + result.stderr
            self.assertEqual(result.returncode, 0, output)
            self.assertIn("GODOT_SMOKE_OK", output)
            self.assertNotIn("SCRIPT ERROR", output)


if __name__ == "__main__":
    unittest.main()
