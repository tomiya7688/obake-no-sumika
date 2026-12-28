from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


# {
#   責務: [
#     PlacementDefinition: 部屋の中の配置物1件（検証済み）を表す
#   ]
#   フィールド: [
#     id: 配置物のID
#     name: 表示用の名前
#     image: 画像のパス
#     source: 元データのパス（無ければ None）
#     tag: 会話から参照するタグ
#     x: 配置のx座標
#     y: 配置のy座標
#     width: 表示幅
#     visible: 表示するかどうか
#   ]
# }
@dataclass(frozen=True)
class PlacementDefinition:
    """One validated object placement in a room."""

    id: str
    name: str
    image: Path
    source: Path | None
    tag: str
    x: int
    y: int
    width: int
    visible: bool
