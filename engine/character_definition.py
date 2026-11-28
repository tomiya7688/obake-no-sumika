from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

# 持ち方の識別子。hands は手、mouth は口でくわえる。
CARRY_STYLES = ("hands", "mouth")


# {"責務": "1キャラクター分の検証済みの見た目・動き・持ち方の設定を保持する",
#  "フィールド": {"id": "会話・イベント連携用ID", "display_name": "表示名", "image": "画像パス",
#    "start_x": "開始X", "start_y": "開始Y", "display_height": "表示身長px",
#    "personality": "行動速度倍率", "native_facing": "元画像の向き",
#    "bubble_y_offset": "吹き出し高さ補正", "behavior_weights": "行動名と重み",
#    "carry_style": "物の持ち方"}}
@dataclass(frozen=True)
class CharacterDefinition:
    """Validated visual and movement settings for one character."""

    id: str
    display_name: str
    image: Path
    start_x: int
    start_y: int
    display_height: int
    personality: float
    native_facing: int
    bubble_y_offset: int
    behavior_weights: tuple[tuple[str, float], ...] = field(default_factory=tuple)
    carry_style: str = "hands"
