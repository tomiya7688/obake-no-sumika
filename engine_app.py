from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from engine.manifest_loader import load_project_manifest

DEFAULT_MANIFEST = Path(__file__).resolve().parent / "engine_project.json"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="プロジェクト統合エンジン")
    # 省略（None）はGUIではホーム、CLIの各操作では同梱の定義を使う
    parser.add_argument("--project", type=Path)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--validate", action="store_true")
    action.add_argument("--describe", action="store_true", help="プロジェクト構成をJSONで表示")
    action.add_argument(
        "--diagnose",
        action="store_true",
        help="構成とデータをまとめて診断（errorがあれば終了コード1）。--json でJSON出力",
    )
    parser.add_argument("--json", action="store_true", help="--diagnose の結果をJSONで表示")
    action.add_argument(
        "--playtest-godot", action="store_true", help="共有データでGodot版を実行（終了まで待機）"
    )
    parser.add_argument("--godot-bin", type=Path, help="Godot 4実行ファイルのパス")
    parser.add_argument("--headless", action="store_true", help="Godotを画面なしで検証")
    parser.add_argument("--test-frames", type=int, help="Godotを指定フレーム数で終了")
    parser.add_argument("--seed", type=int, help="Godotの乱数seedを固定")
    parser.add_argument("--evaluation-log", type=Path, help="Godotの評価ログ（JSONL）の出力先")
    args = parser.parse_args()
    if args.json and not args.diagnose:
        parser.error("--json は --diagnose と併用してください")
    if not args.playtest_godot and (
        args.godot_bin is not None
        or args.headless
        or args.test_frames is not None
        or args.seed is not None
        or args.evaluation_log is not None
    ):
        parser.error(
            "--godot-bin / --headless / --test-frames / --seed / --evaluation-log は"
            " --playtest-godot と併用してください"
        )
    return args


def main() -> int:
    args = parse_args()
    project = args.project or DEFAULT_MANIFEST
    if not (args.validate or args.describe or args.diagnose or args.playtest_godot):
        return run_gui(args.project)
    if args.playtest_godot:
        from engine.godot_runner import run_godot

        # 指定したときだけ渡す（指定なしの呼び出しは従来どおり）
        extra: dict[str, Any] = (
            {"evaluation_log": args.evaluation_log} if args.evaluation_log is not None else {}
        )
        try:
            return run_godot(
                project,
                executable=args.godot_bin,
                headless=args.headless,
                test_frames=args.test_frames,
                seed=args.seed,
                **extra,
            )
        except (OSError, ValueError, RuntimeError) as exc:
            print(f"Godot playtest failed: {exc}", file=sys.stderr)
            return 1
    if args.diagnose:
        from engine.project_diagnostics import ERROR, diagnose_project, summarize, to_json

        diagnostics = diagnose_project(project)
        if args.json:
            print(to_json(diagnostics))
        else:
            for item in diagnostics:
                where = f" ({item.file})" if item.file else ""
                print(f"[{item.severity}] {item.code}: {item.message}{where}")
            counts = summarize(diagnostics)
            print(
                f"診断: error={counts['error']} warning={counts['warning']} info={counts['info']}"
            )
        return 1 if any(item.severity == ERROR for item in diagnostics) else 0
    try:
        manifest = load_project_manifest(project)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(
            f"プロジェクト定義を読み込めませんでした ({project}): {exc}",
            file=sys.stderr,
        )
        return 1
    if args.validate:
        print(
            f"OK: {manifest.name} / editors={len(manifest.editors)} "
            f"/ content={len(manifest.content)}"
        )
        return 0

    def relative(path: Path) -> str:
        return path.relative_to(manifest.root).as_posix()

    description = {
        "name": manifest.name,
        "project_type": manifest.project_type,
        "entrypoint": relative(manifest.entrypoint),
        "editors": [
            {"id": editor.id, "label": editor.label, "script": relative(editor.script)}
            for editor in manifest.editors
        ],
        "content": {name: relative(path) for name, path in manifest.content.items()},
    }
    print(json.dumps(description, ensure_ascii=True, indent=2))
    return 0


# {
#   "責務": "GUIを起動する。--project が無ければホーム、あれば作業画面（読めなければ理由を出したホーム）",
#   "処理": "Tkを読み込み、MainWindow を作り、指定があれば try_open で開いてからイベントループに入る",
#   "引数": {"project": "--project の値（省略時は None）"},
#   "戻り値": "終了コード",
#   "エラー": "Tkinterが無い場合は RuntimeError"
# }
def run_gui(project: Path | None) -> int:
    try:
        import tkinter as tk
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "GUIの起動にはTkinterが必要です。--validate はTkinterなしで実行できます。"
        ) from exc
    from engine.main_window import MainWindow

    root = tk.Tk()
    window = MainWindow(root)
    if project is not None:
        window.try_open(project)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
