from __future__ import annotations

import argparse
import json
from pathlib import Path

import pygame

ROOT = Path(__file__).resolve().parent


def load_room() -> dict:
    return json.loads((ROOT / "room.json").read_text(encoding="utf-8"))


MARGIN = 40
MAX_DT = 0.1


def bounce(x: float, vx: float, dt: float, width: float) -> tuple[float, float]:
    """Move along x and reflect at the walls; the position always ends inside them."""
    dt = min(max(dt, 0.0), MAX_DT)
    x += vx * dt
    low, high = MARGIN, width - MARGIN
    if x <= low:
        x, vx = low, abs(vx)
    elif x >= high:
        x, vx = high, -abs(vx)
    return x, vx


def main() -> int:
    parser = argparse.ArgumentParser(description="Starter engine project")
    parser.add_argument("--test-frames", type=int, default=0)
    args = parser.parse_args()

    room = load_room()
    width = int(room["size"]["width"])
    height = int(room["size"]["height"])
    pygame.init()
    screen = pygame.display.set_mode((width, height))
    pygame.display.set_caption("Observation Project")
    clock = pygame.time.Clock()
    characters = json.loads((ROOT / "characters.json").read_text(encoding="utf-8"))["characters"]
    sprites = []
    for character in characters:
        image = pygame.image.load(str(ROOT / character["image"])).convert_alpha()
        size = int(character["display_height"])
        sprites.append(
            {
                "image": pygame.transform.scale(image, (size, size)),
                "pos": pygame.Vector2(character["start_position"]),
                "velocity": pygame.Vector2(60 if len(sprites) % 2 == 0 else -60, 0),
            }
        )
    frames = 0
    running = True
    while running:
        dt = clock.tick(int(room.get("fps", 60))) / 1000.0
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                running = False
        for sprite in sprites:
            pos, velocity = sprite["pos"], sprite["velocity"]
            pos.x, velocity.x = bounce(pos.x, velocity.x, dt, width)
        top = tuple(room["background"]["gradient"]["top"])
        bottom = tuple(room["background"]["gradient"]["bottom"])
        screen.fill(top)
        pygame.draw.rect(screen, bottom, (0, height * 0.55, width, height * 0.45))
        for sprite in sprites:
            center = (round(sprite["pos"].x), round(sprite["pos"].y))
            screen.blit(sprite["image"], sprite["image"].get_rect(center=center))
        pygame.display.flip()
        frames += 1
        if args.test_frames and frames >= args.test_frames:
            running = False
    pygame.quit()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
