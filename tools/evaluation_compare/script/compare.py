"""Python版とGodot版の評価ログ（JSONL）を、形と範囲の面で比べる。値の一致は求めない。"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

# 呼び出し元の作業ディレクトリではなく、このファイルを基準にしてから取り込む
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

# 両方の実装が必ず出す項目。ここが欠けると比較できない
REQUIRED_GHOST_KEYS = ("name", "x", "y", "vx", "vy", "facing", "action")
REQUIRED_OBJECT_KEYS = ("id", "tag", "x", "y", "visible", "glowing")
NUMERIC_GHOST_KEYS = ("x", "y", "vx", "vy")


# {
#   責務: [
#     load_log: 評価ログ（1行1JSON）を読み、フレーム順の一覧に変換する
#   ]
#   処理: [
#     1: 空行を除いて各行をJSONとして読む
#     2: 各行がオブジェクトで、frame・ghosts・objectsを持つことを確認する
#   ]
#   引数: [
#     path: 評価ログのパス
#   ]
#   戻り値: [
#     frames: 行ごとの辞書の一覧
#   ]
#   エラー: [
#     ValueError: 読めない・空・形が違うとき（どの行かを含める）
#   ]
# }
def load_log(path: Path) -> list[dict]:
    try:
        lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    except OSError as error:
        raise ValueError(f"{path}: 読めません ({error})") from error
    if not lines:
        raise ValueError(f"{path}: 空のログです")
    frames = []
    for number, line in enumerate(lines, start=1):
        try:
            item = json.loads(line)
        except ValueError as error:
            raise ValueError(f"{path}: {number}行目がJSONではありません") from error
        if not isinstance(item, dict):
            raise ValueError(f"{path}: {number}行目がオブジェクトではありません")
        frame = item.get("frame")
        if isinstance(frame, bool) or not isinstance(frame, int):
            raise ValueError(f"{path}: {number}行目に整数のframeがありません")
        for key in ("ghosts", "objects"):
            if not isinstance(item.get(key), list):
                raise ValueError(f"{path}: {number}行目に{key}がありません")
        frames.append(item)
    return frames


# {
#   責務: [
#     summarize: 1つのログから、比較に使う事実（名前・項目・範囲・行動の頻度）を集める
#   ]
#   処理: [
#     1: フレーム数、間隔、増加しているかを数える
#     2: ghostsとobjectsの名前・項目・座標の範囲を集める
#     3: 必須項目の欠け・数値でない座標を問題として記録する
#   ]
#   引数: [
#     frames: load_logの結果
#   ]
#   戻り値: [
#     summary: 事実と問題の辞書
#   ]
# }
def summarize(frames: list[dict]) -> dict:
    numbers = [item["frame"] for item in frames]
    problems: list[str] = []
    if any(later <= earlier for earlier, later in zip(numbers, numbers[1:])):
        problems.append("frameが増加していません")
    ghost_keys: set[str] = set()
    object_keys: set[str] = set()
    names: set[str] = set()
    object_ids: set[str] = set()
    actions: Counter = Counter()
    ranges: dict[str, dict[str, list[float]]] = {}
    for item in frames:
        for ghost in item["ghosts"]:
            if not isinstance(ghost, dict):
                problems.append(f"frame {item['frame']}: ghostがオブジェクトではありません")
                continue
            ghost_keys.update(ghost)
            missing = [key for key in REQUIRED_GHOST_KEYS if key not in ghost]
            if missing:
                problems.append(f"frame {item['frame']}: ghostに{','.join(missing)}がありません")
                continue
            names.add(str(ghost["name"]))
            actions[str(ghost["action"])] += 1
            for key in NUMERIC_GHOST_KEYS:
                value = ghost[key]
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    problems.append(
                        f"frame {item['frame']}: {ghost['name']}の{key}が数値ではありません"
                    )
                    continue
                low_high = ranges.setdefault(str(ghost["name"]), {}).setdefault(key, [value, value])
                low_high[0] = min(low_high[0], value)
                low_high[1] = max(low_high[1], value)
        for entry in item["objects"]:
            if not isinstance(entry, dict):
                problems.append(f"frame {item['frame']}: objectがオブジェクトではありません")
                continue
            object_keys.update(entry)
            missing = [key for key in REQUIRED_OBJECT_KEYS if key not in entry]
            if missing:
                problems.append(f"frame {item['frame']}: objectに{','.join(missing)}がありません")
                continue
            object_ids.add(str(entry["id"]))
    return {
        "frames": len(frames),
        "first_frame": numbers[0],
        "last_frame": numbers[-1],
        "top_keys": sorted({key for item in frames for key in item}),
        "ghost_names": sorted(names),
        "ghost_keys": sorted(ghost_keys),
        "object_ids": sorted(object_ids),
        "object_keys": sorted(object_keys),
        "actions": dict(sorted(actions.items())),
        "ranges": ranges,
        "problems": sorted(set(problems))[:20],
    }


# {
#   責務: [
#     compare: 2つの要約を、「両方で守る契約」と「片方だけの情報」に分けて比べる
#   ]
#   処理: [
#     1: 各ログの問題（必須項目の欠けなど）を契約違反として集める
#     2: キャラクター名と配置物IDの集合が一致するか確認する
#     3: 片方だけにある項目・行動名を、違反ではなく情報として並べる
#   ]
#   引数: [
#     python: Python版の要約
#     godot: Godot版の要約
#   ]
#   戻り値: [
#     report: violations（契約違反）とnotes（情報）を持つ辞書
#   ]
# }
def compare(python: dict, godot: dict) -> dict:
    violations: list[str] = []
    for label, summary in (("Python", python), ("Godot", godot)):
        violations.extend(f"{label}: {problem}" for problem in summary["problems"])
    if python["ghost_names"] != godot["ghost_names"]:
        violations.append(
            f"キャラクター名が違います: Python={python['ghost_names']} Godot={godot['ghost_names']}"
        )
    if python["object_ids"] != godot["object_ids"]:
        violations.append(
            f"配置物IDが違います: Pythonのみ={sorted(set(python['object_ids']) - set(godot['object_ids']))}"
            f" Godotのみ={sorted(set(godot['object_ids']) - set(python['object_ids']))}"
        )
    notes = [
        "乱数列が独立のため、座標・行動の値そのものは比べない（#54）。",
        f"ghost項目 Pythonのみ: {sorted(set(python['ghost_keys']) - set(godot['ghost_keys']))}",
        f"ghost項目 Godotのみ: {sorted(set(godot['ghost_keys']) - set(python['ghost_keys']))}",
        f"行ごとの項目 Pythonのみ: {sorted(set(python['top_keys']) - set(godot['top_keys']))}",
        f"行ごとの項目 Godotのみ: {sorted(set(godot['top_keys']) - set(python['top_keys']))}",
        f"行動名 Pythonのみ: {sorted(set(python['actions']) - set(godot['actions']))}",
        f"行動名 Godotのみ: {sorted(set(godot['actions']) - set(python['actions']))}",
    ]
    return {"violations": violations, "notes": notes, "python": python, "godot": godot}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python-log", type=Path, required=True)
    parser.add_argument("--godot-log", type=Path, required=True)
    parser.add_argument("--json", action="store_true", help="結果をJSONで出す")
    args = parser.parse_args(argv)
    try:
        report = compare(summarize(load_log(args.python_log)), summarize(load_log(args.godot_log)))
    except ValueError as error:
        print(f"入力エラー: {error}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        for label in ("python", "godot"):
            summary = report[label]
            print(
                f"{label}: frames={summary['frames']} ({summary['first_frame']}..{summary['last_frame']})"
                f" ghosts={summary['ghost_names']} objects={len(summary['object_ids'])}"
                f" actions={summary['actions']}"
            )
        for note in report["notes"]:
            print(f"  note: {note}")
        for violation in report["violations"]:
            print(f"  VIOLATION: {violation}")
        print("互換" if not report["violations"] else "契約違反あり")
    return 1 if report["violations"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
