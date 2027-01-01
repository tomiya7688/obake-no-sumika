"""Godot版（Linux / Windows）の配布 zip: 組み立ての規則と、実際の書き出し・起動を確認する。"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "release"))

import build_godot_dist  # noqa: E402
from build_release import (  # noqa: E402
    DEFAULT_MANIFEST,
    ReleaseBuildError,
    load_manifest,
    read_version,
)

from tests.godot_support import find_test_godot  # noqa: E402

GODOT = find_test_godot()


TEMPLATES = {"linux": "linux_release.x86_64", "windows": "windows_release_x86_64.exe"}


# {
#   "責務": {"has_export_templates": "指定した書き出し先のテンプレート（Godotと同じ版）の有無を調べる"},
#   "処理": [
#     "Godot の版を調べ、OSごとのテンプレート置き場にファイルがあるかを返す",
#     "OBAKE_REQUIRE_EXPORT_TEMPLATES がその書き出し先なら、無いときは失敗にする（CIで省略させない）"
#   ],
#   "引数": {"platform": "linux または windows"},
#   "戻り値": ["テンプレートがあれば True"]
# }
def has_export_templates(platform: str) -> bool:
    found = False
    if GODOT:
        version = subprocess.run(
            [str(GODOT), "--version"], capture_output=True, text=True, timeout=30
        ).stdout.strip()
        # 例: 4.7.2.stable.official.ed1daf0bf -> 4.7.2.stable
        short = ".".join(version.split(".")[:4]) if version else ""
        if sys.platform == "win32":
            base = Path(os.environ.get("APPDATA", "")) / "Godot"
        else:
            base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "godot"
        found = (base / "export_templates" / short / TEMPLATES[platform]).is_file()
    if not found and os.environ.get("OBAKE_REQUIRE_EXPORT_TEMPLATES") == platform:
        raise RuntimeError(f"{platform} の Godot エクスポートテンプレートがありません")
    return found


class GodotDistRuleTests(unittest.TestCase):
    def test_manifest_points_at_the_exported_executable_and_has_no_editors(self) -> None:
        source = json.loads((ROOT / "engine_project.json").read_text(encoding="utf-8"))
        manifest = build_godot_dist.godot_manifest(source, "ObakeNoSumika.x86_64")
        self.assertEqual(manifest["entrypoint"], "ObakeNoSumika.x86_64")
        self.assertEqual(manifest["editors"], [])
        for key in ("schema_version", "name", "project_type", "content_manifest"):
            self.assertEqual(manifest[key], source[key])
        self.assertNotEqual(source["entrypoint"], manifest["entrypoint"])  # 元は変えない

    # {
    #   "責務": {"test_manifest_lists_only_shared_data_and_no_python": "配布する一覧と書き出し設定を検査する"},
    #   "処理": ["Linux と Windows が同じ共有データだけを入れ、Python を含まないことを確認する"],
    #   "引数": {},
    #   "戻り値": []
    # }
    def test_manifest_lists_only_shared_data_and_no_python(self) -> None:
        manifest = load_manifest(DEFAULT_MANIFEST)
        spec = manifest["godot_linux"]
        for entry in spec["include"]:
            self.assertFalse(entry.endswith(".py"), entry)
        for required in ("room.json", "characters.json", "conversations.json", "events.json"):
            self.assertIn(required, spec["include"])
        self.assertEqual(spec["preset"], "Linux x86_64")
        windows = manifest["godot_windows"]
        self.assertEqual(windows["include"], spec["include"])
        self.assertEqual(windows["preset"], "Windows Desktop")
        self.assertEqual(windows["executable"], "ObakeNoSumika.exe")

    # {
    #   "責務": {"test_unknown_platform_is_rejected": "未対応の書き出し先を拒否することを検査する"},
    #   "処理": ["macos を指定して ReleaseBuildError になることを確認する"],
    #   "引数": {},
    #   "戻り値": []
    # }
    def test_unknown_platform_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ReleaseBuildError):
                build_godot_dist.build_godot_dist(
                    ROOT, DEFAULT_MANIFEST, Path("godot"), Path(directory), "macos"
                )

    # {
    #   "責務": {"test_windows_preset_metadata_matches_version_and_signature": "Windows の書き出し設定を検査する"},
    #   "処理": ["版が VERSION と一致し、製品名・作者・未署名・アイコンの指定があることを確認する"],
    #   "引数": {},
    #   "戻り値": []
    # }
    def test_windows_preset_metadata_matches_version_and_signature(self) -> None:
        preset = (ROOT / "godot" / "export_presets.cfg").read_text(encoding="utf-8")
        windows = preset[preset.index('name="Windows Desktop"') :]
        version = read_version(ROOT)
        for key in ("file_version", "product_version"):
            self.assertIn(f'application/{key}="{version}.0"', windows)
        for line in (
            'exclude_filter="tests/*"',
            "binary_format/embed_pck=false",
            'binary_format/architecture="x86_64"',
            "codesign/enable=false",
            'application/product_name="おばけの住処"',
            'application/company_name="Tomiya"',
            'application/copyright="Tomiya"',
            'application/icon="res://icon.ico"',
        ):
            self.assertIn(line, windows)
        self.assertTrue((ROOT / "godot" / "icon.ico").is_file())
        project = (ROOT / "godot" / "project.godot").read_text(encoding="utf-8")
        self.assertIn('config/name="おばけの住処"\n', project)

    # {
    #   "責務": {"test_workflow_runs_for_every_shipped_file": "CI の起動条件と権限を検査する"},
    #   "処理": ["配布に入るファイルが paths にあり、権限が読み取りだけで action が SHA 固定であることを確認する"],
    #   "引数": {},
    #   "戻り値": []
    # }
    def test_workflow_runs_for_every_shipped_file(self) -> None:
        workflow = (ROOT / ".github/workflows/godot-dist.yml").read_text(encoding="utf-8")
        block = workflow[workflow.index("    paths:") : workflow.index("permissions:")]
        patterns = re.findall(r'- "([^"]+)"', block)
        shipped = load_manifest(DEFAULT_MANIFEST)["godot_windows"]["include"]
        for entry in [*shipped, "engine_project.json", ".github/workflows/godot-dist.yml"]:
            expected = f"{entry}/**" if (ROOT / entry).is_dir() else entry
            self.assertIn(expected, patterns)
        for entry in ("godot/**", "tools/release/**"):
            self.assertIn(entry, patterns)
        self.assertIn("permissions:\n  contents: read\n", workflow)
        self.assertNotIn(": write", workflow)
        for action in re.findall(r"uses: (\S+)", workflow):
            self.assertRegex(action, r"@[0-9a-f]{40}$")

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


@unittest.skipUnless(
    has_export_templates("linux"), "Godot or its Linux export templates unavailable"
)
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


# {
#   "責務": {"GodotWindowsDistBuildTests": "Windows 版の実際の書き出しを検査する"},
#   "フィールド": {}
# }
@unittest.skipUnless(
    has_export_templates("windows"), "Godot or its Windows export templates unavailable"
)
class GodotWindowsDistBuildTests(unittest.TestCase):
    # {
    #   "責務": {"test_windows_zip_is_reproducible_and_has_the_executable_and_pack": "Windows 版の zip を実際に作って検査する"},
    #   "処理": ["2回作って一致することと、EXE・pck・README・VERSION があり Python が無いことを確認する"],
    #   "引数": {},
    #   "戻り値": []
    # }
    def test_windows_zip_is_reproducible_and_has_the_executable_and_pack(self) -> None:
        with tempfile.TemporaryDirectory() as first, tempfile.TemporaryDirectory() as second:
            one, two = (
                build_godot_dist.build_godot_dist(
                    ROOT, DEFAULT_MANIFEST, GODOT, Path(directory), "windows"
                )
                for directory in (first, second)
            )
            self.assertEqual(one.read_bytes(), two.read_bytes())
            prefix = f"obake-no-sumika-godot-windows-v{read_version(ROOT)}"
            with zipfile.ZipFile(one) as archive:
                names = archive.namelist()
                for name in ("ObakeNoSumika.exe", "ObakeNoSumika.pck", "README.txt", "VERSION"):
                    self.assertIn(f"{prefix}/{name}", names)
                self.assertFalse([name for name in names if name.endswith(".py")])


if __name__ == "__main__":
    unittest.main()
