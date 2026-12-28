from __future__ import annotations

import pygame

from .room_definition import RoomDefinition


# {
#   責務: [
#     RoomRenderer: 検証済みの部屋の定義から、静止した背景を描く
#   ]
#   フィールド: [
#     definition: 描画に使う部屋の定義
#   ]
# }
class RoomRenderer:
    """Render a static room background from a validated definition."""

    def __init__(self, definition: RoomDefinition) -> None:
        self.definition = definition

    # {
    #   責務: [
    #     render: 背景の画像を1枚作る
    #   ]
    #   処理: [
    #     1: 上から下への色の帯を描く
    #     2: 多角形の層を順に描く
    #     3: 周辺の暗い縁を重ねる
    #   ]
    #   引数: []
    #   戻り値: [
    #     surface: 背景の pygame.Surface
    #   ]
    # }
    def render(self) -> pygame.Surface:
        room = self.definition
        background = pygame.Surface((room.width, room.height)).convert()
        self._draw_gradient(background)
        for color, points in room.polygon_layers:
            pygame.draw.polygon(background, color, points)
        background.blit(self._render_vignette(), (0, 0))
        return background

    def _draw_gradient(self, surface: pygame.Surface) -> None:
        room = self.definition
        for y in range(0, room.height, room.gradient_step):
            depth = y / room.height
            color = tuple(
                int(start + depth * (end - start))
                for start, end in zip(room.gradient_top, room.gradient_bottom)
            )
            pygame.draw.rect(surface, color, (0, y, room.width, room.gradient_step))

    def _render_vignette(self) -> pygame.Surface:
        room = self.definition
        vignette = pygame.Surface((room.width, room.height), pygame.SRCALPHA)
        for inset in range(0, room.vignette_max_inset, room.vignette_step):
            alpha = max(
                room.vignette_min_alpha,
                room.vignette_alpha_start - inset // room.vignette_alpha_divisor,
            )
            pygame.draw.rect(
                vignette,
                (*room.vignette_color, alpha),
                pygame.Rect(
                    inset,
                    inset // 2,
                    room.width - inset * 2,
                    room.height - inset,
                ),
                width=room.vignette_border_width,
                border_radius=room.vignette_radius,
            )
        return vignette
