from __future__ import annotations

import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

from tools.screenshots.capture_godot import (
    ScreenshotError,
    build_command,
    decode_png,
    frames_by_numbers,
    frames_in_range,
    is_uniform_png,
    parse_picks,
    run_capture,
    select_representative,
    split_game_args,
)


def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    return b if pb <= pc else c


def _filter_row(kind: int, row: bytes, previous: bytes, bpp: int) -> bytes:
    # テスト用の独立したPNG行フィルター（抽出道具の復元を逆向きに確かめるため）。
    out = bytearray()
    for i, value in enumerate(row):
        a = row[i - bpp] if i >= bpp else 0
        b = previous[i]
        c = previous[i - bpp] if i >= bpp else 0
        if kind == 0:
            predictor = 0
        elif kind == 1:
            predictor = a
        elif kind == 2:
            predictor = b
        elif kind == 3:
            predictor = (a + b) // 2
        else:
            predictor = _paeth(a, b, c)
        out.append((value - predictor) & 0xFF)
    return bytes(out)


def _write_png(
    path: Path, width: int, height: int, pixels: list[list[tuple[int, int, int]]], kinds: list[int]
) -> None:
    bpp = 3
    stride = width * bpp
    raw = bytearray()
    previous = bytes(stride)
    for y in range(height):
        row = bytes(channel for pixel in pixels[y] for channel in pixel)
        raw.append(kinds[y])
        raw.extend(_filter_row(kinds[y], row, previous, bpp))
        previous = row

    def chunk(kind: bytes, body: bytes) -> bytes:
        return (
            struct.pack(">I", len(body))
            + kind
            + body
            + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF)
        )

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    data = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(bytes(raw)))
        + chunk(b"IEND", b"")
    )
    path.write_bytes(data)


class CaptureCommandTests(unittest.TestCase):
    def test_command_uses_movie_writer_and_puts_game_args_after_separator(self) -> None:
        command = build_command(
            Path("godot.exe"), Path("godot"), Path("out/f.png"), 30, 5, ["--seed", "4"]
        )
        self.assertEqual(command[0], "godot.exe")
        self.assertIn("--write-movie", command)
        self.assertEqual(command[command.index("--write-movie") + 1], str(Path("out/f.png")))
        self.assertEqual(command[command.index("--fixed-fps") + 1], "30")
        self.assertEqual(command[command.index("--quit-after") + 1], "5")
        self.assertNotIn("--headless", command)
        self.assertEqual(command[-3:], ["--", "--seed", "4"])

    def test_split_game_args_keeps_arguments_after_first_separator(self) -> None:
        own, game = split_game_args(["--count", "3", "--", "--seed", "4", "--", "x"])
        self.assertEqual(own, ["--count", "3"])
        self.assertEqual(game, ["--seed", "4", "--", "x"])

    def test_split_game_args_without_separator_returns_no_game_args(self) -> None:
        self.assertEqual(split_game_args(["--count", "3"]), (["--count", "3"], []))


class RepresentativeFrameTests(unittest.TestCase):
    def setUp(self) -> None:
        self.frames = [Path(f"f{number:08d}.png") for number in range(10)]

    def test_evenly_spaced_frames_include_first_and_last(self) -> None:
        selected = select_representative(self.frames, 3)
        self.assertEqual(
            [path.name for path in selected], ["f00000000.png", "f00000004.png", "f00000009.png"]
        )

    def test_count_at_least_total_returns_every_frame(self) -> None:
        self.assertEqual(select_representative(self.frames, 10), self.frames)
        self.assertEqual(select_representative(self.frames, 50), self.frames)

    def test_single_frame_is_taken_from_the_middle(self) -> None:
        self.assertEqual(select_representative(self.frames, 1), [self.frames[5]])

    def test_zero_count_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            select_representative(self.frames, 0)

    def test_range_filter_is_half_open(self) -> None:
        selected = frames_in_range(self.frames, 2, 5)
        self.assertEqual(
            [path.name for path in selected], ["f00000002.png", "f00000003.png", "f00000004.png"]
        )

    def test_picks_return_requested_frames_in_order(self) -> None:
        self.assertEqual(frames_by_numbers(self.frames, [7, 1]), [self.frames[7], self.frames[1]])

    def test_missing_pick_is_reported(self) -> None:
        with self.assertRaises(ScreenshotError):
            frames_by_numbers(self.frames, [3, 99])

    def test_parse_picks_ignores_empty_items(self) -> None:
        self.assertEqual(parse_picks("100, 205,,425"), [100, 205, 425])
        self.assertEqual(parse_picks(""), [])

    def test_parse_picks_rejects_negative_numbers(self) -> None:
        with self.assertRaises(ScreenshotError):
            parse_picks("-1")


class UniformFrameTests(unittest.TestCase):
    def test_every_filter_type_decodes_back_to_the_same_pixels(self) -> None:
        pixels = [
            [((x * 31 + y * 7) % 256, (x * 5) % 256, (y * 90) % 256) for x in range(4)]
            for y in range(5)
        ]
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "mixed.png"
            _write_png(path, 4, 5, pixels, [0, 1, 2, 3, 4])
            width, height, bpp, decoded = decode_png(path.read_bytes())
            expected = bytes(channel for row in pixels for pixel in row for channel in pixel)
            self.assertEqual((width, height, bpp), (4, 5, 3))
            self.assertEqual(decoded, expected)
            self.assertFalse(is_uniform_png(path))

    def test_single_colour_image_is_uniform(self) -> None:
        pixels = [[(10, 20, 30)] * 6 for _ in range(4)]
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "flat.png"
            _write_png(path, 6, 4, pixels, [0, 2, 4, 1])
            self.assertTrue(is_uniform_png(path))

    def test_one_different_pixel_is_not_uniform(self) -> None:
        pixels = [[(10, 20, 30)] * 6 for _ in range(4)]
        pixels[3][5] = (11, 20, 30)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "almost.png"
            _write_png(path, 6, 4, pixels, [0, 0, 0, 0])
            self.assertFalse(is_uniform_png(path))


class RunCaptureTests(unittest.TestCase):
    def test_nonzero_exit_of_godot_is_a_capture_failure(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(ScreenshotError):
                run_capture(
                    Path(sys.executable),
                    Path(temp),
                    Path(temp) / "out",
                    Path(temp),
                    30,
                    5,
                    1,
                    0,
                    None,
                    [],
                    60.0,
                )


if __name__ == "__main__":
    unittest.main()
