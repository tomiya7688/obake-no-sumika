"""Godot版（Linux / Windows の x86_64）の配布 zip を、同じ内容で再生成する。

使い方:
    python tools/release/build_godot_dist.py --godot /path/to/Godot --output-dir dist
    python tools/release/build_godot_dist.py --godot /path/to/Godot --platform windows

Godot 4.x の実行ファイルと、同じ版のエクスポートテンプレートが必要。
書き出した実行ファイル・パッケージ（.pck）と、共有データ（JSON/PNG）だけを入れる。
Python のゲームやエディターは入れない。
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from build_release import (  # noqa: E402
    DEFAULT_MANIFEST,
    PROJECT_ROOT,
    ReleaseBuildError,
    build_archive,
    expand_entries,
    load_manifest,
    read_version,
    sha256_of,
)

PLATFORMS = ("linux", "windows")


# {
#   責務: [
#     godot_manifest: 配布物の中の engine_project.json を作る
#   ]
#   処理: [
#     1: 元の engine_project.json を読む
#     2: entrypoint を書き出した実行ファイルにし、editors を空にする（エディターはPythonの別の配布物）
#   ]
#   引数: [
#     source: リポジトリの engine_project.json の内容
#     executable: 書き出した実行ファイルの名前
#   ]
#   戻り値: [
#     manifest: 配布物用のマニフェスト
#   ]
# }
def godot_manifest(source: dict, executable: str) -> dict:
    manifest = dict(source)
    manifest["entrypoint"] = executable
    manifest["editors"] = []
    return manifest


def run_export(godot: Path, root: Path, preset: str, destination: Path) -> None:
    command = [
        str(godot),
        "--headless",
        "--path",
        str(root / "godot"),
        "--export-release",
        preset,
        str(destination),
    ]
    result = subprocess.run(
        command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600
    )
    output = result.stdout + result.stderr
    if result.returncode != 0 or not destination.is_file() or "ERROR:" in output:
        raise ReleaseBuildError(
            f"Godot の書き出しに失敗しました (exit={result.returncode}):\n{output[-2000:]}"
        )


# {
#   責務: [
#     build_godot_dist: Godot版の配布 zip を作る
#   ]
#   処理: [
#     1: 一時フォルダーに、書き出した実行ファイルとパッケージを作る
#     2: 共有データ・ライセンス・VERSION・READMEを置き、配布用の engine_project.json を生成する
#     3: ファイル順・時刻・権限を固定して zip にする（Linuxの実行ファイルだけ実行権限つき）
#   ]
#   引数: [
#     root: リポジトリのルート
#     manifest_path: release_manifest.json
#     godot: Godot 4 の実行ファイル
#     output_dir: zip の出力先
#     platform: 書き出し先（linux または windows。省略時は linux）
#   ]
#   戻り値: [
#     archive: 作った zip のパス
#   ]
#   副作用: [
#     godot/.godot（取り込みの一時ファイル）を作ることがある。zip と一時フォルダーを書く
#   ]
#   エラー: [
#     ReleaseBuildError: 設定が不正、書き出しに失敗したとき
#   ]
# }
def build_godot_dist(
    root: Path, manifest_path: Path, godot: Path, output_dir: Path, platform: str = "linux"
) -> Path:
    if platform not in PLATFORMS:
        raise ReleaseBuildError(f"未対応の platform です: {platform}")
    manifest = load_manifest(manifest_path)
    key = f"godot_{platform}"
    spec = manifest.get(key)
    if not isinstance(spec, dict) or not spec.get("executable") or not spec.get("preset"):
        raise ReleaseBuildError(f"manifest に {key} の設定がありません")
    executable = spec["executable"]
    version = read_version(root)
    prefix = f"obake-no-sumika-godot-{platform}-v{version}"
    with tempfile.TemporaryDirectory(prefix="godot-dist-") as directory:
        staging = Path(directory)
        run_export(godot, root, spec["preset"], staging / executable)
        for entry in expand_entries(root, spec["include"], manifest):
            target = staging / entry
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(root / entry, target)
        source = json.loads((root / "engine_project.json").read_text(encoding="utf-8"))
        (staging / "engine_project.json").write_text(
            json.dumps(godot_manifest(source, executable), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        shutil.copyfile(Path(__file__).with_name(f"{key}_README.txt"), staging / "README.txt")
        pack = Path(executable).with_suffix(".pck").name
        if not (staging / pack).is_file():
            raise ReleaseBuildError(f"書き出しに {pack} がありません")
        files = sorted(
            path.relative_to(staging).as_posix() for path in staging.rglob("*") if path.is_file()
        )
        destination = output_dir / f"{prefix}.zip"
        runnable = frozenset({executable}) if platform == "linux" else frozenset()
        build_archive(staging, files, prefix, destination, executable=runnable)
    return destination


# {
#   責務: [
#     main: コマンドラインから Godot版の配布 zip を作る
#   ]
#   処理: [
#     1: 引数を読む（--platform の省略時は linux）
#     2: zip を作り、SHA256 とファイル名を表示する。失敗は理由を表示する
#   ]
#   引数: [
#     argv: コマンドライン引数（省略時は実行時の引数）
#   ]
#   戻り値: [
#     code: 成功は0、失敗は1
#   ]
# }
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--godot", type=Path, required=True, help="Godot 4 の実行ファイル")
    parser.add_argument("--output-dir", type=Path, default=PROJECT_ROOT / "dist")
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--root", type=Path, default=PROJECT_ROOT)
    parser.add_argument("--platform", choices=PLATFORMS, default="linux")
    args = parser.parse_args(argv)
    try:
        archive = build_godot_dist(
            args.root.resolve(),
            args.manifest,
            args.godot.resolve(),
            args.output_dir,
            args.platform,
        )
    except (ReleaseBuildError, OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"godot dist build failed: {error}", file=sys.stderr)
        return 1
    print(f"{sha256_of(archive)}  {archive.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
