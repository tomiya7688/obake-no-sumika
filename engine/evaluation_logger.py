from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable


# {
#   責務: [
#     EvaluationLogger: 開発時の挙動確認のため、フレームごとの状態をJSONL形式で書く
#   ]
#   フィールド: [
#     path: 出力先のファイル
#     sample_interval: 何フレームごとに書くか（1以上）
#     file: 開いている出力ファイル
#   ]
# }
class EvaluationLogger:
    """Write compact JSONL snapshots for development-time behavior checks."""

    def __init__(self, path: Path, sample_interval: int = 1) -> None:
        if sample_interval < 1:
            raise ValueError("sample_interval must be 1 or greater")
        self.path = path
        self.sample_interval = sample_interval
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.file = self.path.open("w", encoding="utf-8")

    # {
    #   責務: [
    #     log_frame: 1フレーム分の幽霊と配置物の状態を、1行のJSONとして書く
    #   ]
    #   処理: [
    #     1: sample_interval に合わないフレームは書かない
    #     2: 幽霊と配置物を保存用の辞書にする
    #     3: 1行のJSONとして書き、すぐ flush する
    #   ]
    #   引数: [
    #     frame: フレーム番号
    #     elapsed: 経過秒
    #     ghosts: 幽霊の一覧
    #     objects: 配置物の一覧
    #   ]
    #   戻り値: []
    # }
    def log_frame(
        self,
        frame: int,
        elapsed: float,
        ghosts: Iterable[object],
        objects: Iterable[object],
    ) -> None:
        if frame % self.sample_interval != 0:
            return
        payload = {
            "frame": frame,
            "elapsed": round(elapsed, 4),
            "ghosts": [self._ghost_payload(ghost) for ghost in ghosts],
            "objects": [self._object_payload(item) for item in objects],
        }
        self.file.write(json.dumps(payload, ensure_ascii=False) + "\n")
        self.file.flush()

    # {
    #   責務: [
    #     close: 出力ファイルを閉じる
    #   ]
    #   処理: [
    #     1: file を close する
    #   ]
    #   引数: []
    #   戻り値: []
    # }
    def close(self) -> None:
        self.file.close()

    def _ghost_payload(self, ghost: object) -> dict[str, object]:
        position = getattr(ghost, "position")
        velocity = getattr(ghost, "velocity")
        click_target = getattr(ghost, "click_target", None)
        return {
            "name": getattr(ghost, "name", ""),
            "x": round(float(position.x), 3),
            "y": round(float(position.y), 3),
            "vx": round(float(velocity.x), 3),
            "vy": round(float(velocity.y), 3),
            "facing": int(getattr(ghost, "facing", 1)),
            "action": getattr(ghost, "current_action", ""),
            "turning": bool(getattr(ghost, "turning", False)),
            "spin": getattr(ghost, "spin_elapsed", None) is not None,
            "talk": getattr(ghost, "talk_text", ""),
            "target": self._vector_payload(click_target),
        }

    def _object_payload(self, item: object) -> dict[str, object]:
        rect = getattr(item, "rect")
        return {
            "id": getattr(item, "id", ""),
            "tag": getattr(item, "tag", ""),
            "x": int(rect.centerx),
            "y": int(rect.centery),
            "visible": bool(getattr(item, "visible", False)),
            "glowing": bool(getattr(item, "glowing", False)),
        }

    def _vector_payload(self, value: object | None) -> dict[str, float] | None:
        if value is None:
            return None
        return {
            "x": round(float(getattr(value, "x")), 3),
            "y": round(float(getattr(value, "y")), 3),
        }
