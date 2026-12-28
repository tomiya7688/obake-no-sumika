from __future__ import annotations

from dataclasses import dataclass

Color = tuple[int, int, int]
Point = tuple[int, int]
PolygonLayer = tuple[Color, tuple[Point, ...]]


# {
#   責務: [
#     RoomDefinition: 検証済みの部屋の形・動作範囲・描画設定を持つ
#   ]
#   フィールド: [
#     width: 部屋の幅（px）
#     height: 部屋の高さ（px）
#     fps: 毎秒のフレーム数
#     movement_bounds: キャラクターが動ける範囲（部屋の内側）
#     water_rest_area: 水辺の休憩エリアの範囲（部屋の内側）
#     conversation_distance: 会話を始める距離
#     mote_*: 浮遊する粒（数・範囲・速さ・大きさ・色・透明度）
#     gradient_*: 背景の上から下への色の帯（色・帯の高さ）
#     polygon_layers: 背景に描く多角形の層（色と頂点の並び）
#     vignette_*: 周辺の暗い縁の描き方（色・幅・角の丸み・透明度）
#   ]
# }
@dataclass(frozen=True)
class RoomDefinition:
    """Validated room geometry, behavior zones, and drawing settings."""

    width: int
    height: int
    fps: int
    movement_bounds: tuple[int, int, int, int]
    water_rest_area: tuple[int, int, int, int]
    conversation_distance: float
    mote_count: int
    mote_x_range: tuple[float, float]
    mote_y_range: tuple[float, float]
    mote_reset_y_range: tuple[float, float]
    mote_top: float
    mote_speed_range: tuple[float, float]
    mote_drift_speed: float
    mote_drift_amount: float
    mote_radii: tuple[int, ...]
    mote_alpha_range: tuple[int, int]
    mote_color: Color
    gradient_top: Color
    gradient_bottom: Color
    gradient_step: int
    polygon_layers: tuple[PolygonLayer, ...]
    vignette_color: Color
    vignette_max_inset: int
    vignette_step: int
    vignette_border_width: int
    vignette_radius: int
    vignette_alpha_start: int
    vignette_alpha_divisor: int
    vignette_min_alpha: int
