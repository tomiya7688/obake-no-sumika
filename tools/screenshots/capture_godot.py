"""Godot の描画フレームを書き出し、代表フレームだけを出力フォルダーへ残す道具。

配布前CIで UI・アニメーションの目視確認用 PNG を作る。描画には --write-movie を使うため
--headless は使わない。CI では xvfb-run の下で実行する。
"""

from __future__ import annotations

import argparse
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
FRAME_PATTERN = re.compile(r"^f(\d{8})\.png$")
# 描画ドライバーは OpenGL に固定する。CI の xvfb・ソフトウェア描画と、手元の Windows で同じ経路を通すため。
RENDER_ARGS = ["--rendering-method", "gl_compatibility", "--rendering-driver", "opengl3"]


class ScreenshotError(Exception):
    """撮影・判定の失敗を表す例外。"""


# {
#   "責務": { "split_game_args": "コマンドライン引数を道具用と、ゲームへ渡す引数に分ける" },
#   "処理": ["最初の -- より前を道具の引数にする", "後ろをゲームの引数として返す"],
#   "引数": { "argv": "コマンドライン引数の一覧" },
#   "戻り値": { "parts": "（道具の引数の一覧, ゲームの引数の一覧）の組" }
# }
def split_game_args(argv: list[str]) -> tuple[list[str], list[str]]:
    if "--" not in argv:
        return list(argv), []
    index = argv.index("--")
    return argv[:index], argv[index + 1 :]


# {
#   "責務": { "build_command": "Godot を描画書き出しモードで起動するコマンドを組み立てる" },
#   "処理": ["エンジンの実行ファイル、プロジェクト、書き出し先、描画ドライバーを並べる", "終了フレーム数と FPS を固定する", "-- の後ろにゲームの引数を置く"],
#   "引数": {
#     "godot": "Godot の実行ファイル",
#     "project_dir": "Godot プロジェクトのフォルダー",
#     "movie_png": "書き出すフレーム名の基準（例: f.png）",
#     "fps": "固定するフレームレート",
#     "quit_after": "描画するフレーム数",
#     "game_args": "ゲームへ渡す引数"
#   },
#   "戻り値": { "command": "subprocess へ渡す引数の一覧" }
# }
def build_command(
    godot: Path,
    project_dir: Path,
    movie_png: Path,
    fps: int,
    quit_after: int,
    game_args: list[str],
) -> list[str]:
    return [
        str(godot),
        "--path",
        str(project_dir),
        *RENDER_ARGS,
        "--write-movie",
        str(movie_png),
        "--fixed-fps",
        str(fps),
        "--quit-after",
        str(quit_after),
        "--",
        *game_args,
    ]


# {
#   "責務": { "frame_number": "書き出されたフレーム名から連番を取り出す" },
#   "処理": ["f00000000.png の形式に一致するか調べる", "一致すれば連番を返す"],
#   "引数": { "path": "書き出されたフレームのパス" },
#   "戻り値": { "number": "フレーム番号。形式が違えば None" }
# }
def frame_number(path: Path) -> int | None:
    match = FRAME_PATTERN.match(path.name)
    return int(match.group(1)) if match else None


# {
#   "責務": { "number_of": "フレーム名から番号を取り出し、形式が違えば失敗にする" },
#   "処理": ["frame_number で番号を読む", "読めなければ失敗にする"],
#   "引数": { "path": "フレームのパス" },
#   "戻り値": { "number": "フレーム番号" }
# }
def number_of(path: Path) -> int:
    number = frame_number(path)
    if number is None:
        raise ScreenshotError(f"フレーム名の形式が違います: {path.name}")
    return number


# {
#   "責務": { "list_frames": "書き出し先のフレームを番号順に集める" },
#   "処理": ["f数字8桁.png の名前だけを対象にする", "フレーム番号の昇順に並べる"],
#   "引数": { "directory": "Godot が書き出したフォルダー" },
#   "戻り値": { "frames": "フレームのパスの一覧（0件もあり得る）" }
# }
def list_frames(directory: Path) -> list[Path]:
    frames = [path for path in directory.glob("f*.png") if frame_number(path) is not None]
    return sorted(frames, key=lambda path: frame_number(path) or 0)


# {
#   "責務": { "select_representative": "フレーム一覧から等間隔の代表フレームを選ぶ" },
#   "処理": ["件数が足りれば全部を返す", "先頭と末尾を含めて等間隔の位置を計算する", "重複を除いて順番どおりに返す"],
#   "引数": {
#     "frames": "番号順のフレーム一覧",
#     "count": "欲しい代表フレームの数（1以上）"
#   },
#   "戻り値": { "selected": "選んだフレームの一覧" }
# }
def select_representative(frames: list[Path], count: int) -> list[Path]:
    if count < 1:
        raise ValueError("count は1以上にしてください")
    total = len(frames)
    if count >= total:
        return list(frames)
    if count == 1:
        return [frames[total // 2]]
    indexes = sorted({round(i * (total - 1) / (count - 1)) for i in range(count)})
    return [frames[index] for index in indexes]


# {
#   "責務": { "frames_in_range": "フレーム番号が指定範囲に入るものだけを残す" },
#   "処理": ["番号が first 以上 last 未満のものを残す", "last が None なら上限を設けない"],
#   "引数": {
#     "frames": "番号順のフレーム一覧",
#     "first": "最初のフレーム番号（含む）",
#     "last": "終わりのフレーム番号（含まない）。None なら上限なし"
#   },
#   "戻り値": { "selected": "範囲内のフレームの一覧" }
# }
def frames_in_range(frames: list[Path], first: int, last: int | None) -> list[Path]:
    selected: list[Path] = []
    for path in frames:
        number = frame_number(path)
        if number is None or number < first:
            continue
        if last is not None and number >= last:
            continue
        selected.append(path)
    return selected


# {
#   "責務": { "frames_by_numbers": "指定したフレーム番号のフレームを、指定順どおりに集める" },
#   "処理": ["各番号に一致するフレームを探す", "1枚でも無ければ失敗にし、どの番号が無いかを示す"],
#   "引数": {
#     "frames": "番号順のフレーム一覧",
#     "numbers": "欲しいフレーム番号の一覧"
#   },
#   "戻り値": { "selected": "指定順に並べたフレームの一覧" }
# }
def frames_by_numbers(frames: list[Path], numbers: list[int]) -> list[Path]:
    by_number = {frame_number(path): path for path in frames}
    missing = [number for number in numbers if number not in by_number]
    if missing:
        raise ScreenshotError(f"指定のフレームが書き出されていません: {missing}")
    return [by_number[number] for number in numbers]


# {
#   "責務": { "parse_picks": "--pick の文字列を、フレーム番号の一覧にする" },
#   "処理": ["カンマで分ける", "空の要素を除き、整数に変換する", "負の値は失敗にする"],
#   "引数": { "text": "例: 100,205,425" },
#   "戻り値": { "numbers": "フレーム番号の一覧。空文字なら空の一覧" }
# }
def parse_picks(text: str) -> list[int]:
    numbers: list[int] = []
    for item in text.split(","):
        item = item.strip()
        if not item:
            continue
        number = int(item)
        if number < 0:
            raise ScreenshotError(f"フレーム番号は0以上にしてください: {number}")
        numbers.append(number)
    return numbers


# {
#   "責務": { "decode_png": "8bitのRGB/RGBA PNGを画素のバイト列へ復元する" },
#   "処理": ["チャンクを読んで IHDR と IDAT を集める", "zlib で展開する", "各行のフィルターを戻す"],
#   "引数": { "data": "PNGファイルの全バイト列" },
#   "戻り値": { "pixels": "（幅, 高さ, 1画素のバイト数, 行ごとに戻した画素データ）の組" }
# }
def decode_png(data: bytes) -> tuple[int, int, int, bytes]:
    if data[:8] != PNG_SIGNATURE:
        raise ScreenshotError("PNG の署名がありません")
    position = 8
    header: bytes | None = None
    compressed: list[bytes] = []
    while position + 8 <= len(data):
        length = struct.unpack(">I", data[position : position + 4])[0]
        kind = data[position + 4 : position + 8]
        body = data[position + 8 : position + 8 + length]
        position += 12 + length
        if kind == b"IHDR":
            header = body
        elif kind == b"IDAT":
            compressed.append(body)
        elif kind == b"IEND":
            break
    if header is None or not compressed:
        raise ScreenshotError("PNG の IHDR か IDAT がありません")
    width, height, bit_depth, color_type, _, _, interlace = struct.unpack(">IIBBBBB", header[:13])
    channels = {2: 3, 6: 4}.get(color_type)
    if channels is None or bit_depth != 8 or interlace != 0:
        raise ScreenshotError(f"未対応の PNG 形式です（色種別 {color_type}、深さ {bit_depth}）")
    bpp = channels
    stride = width * bpp
    raw = zlib.decompress(b"".join(compressed))
    if len(raw) != height * (stride + 1):
        raise ScreenshotError("PNG の画素データの長さが合いません")
    return width, height, bpp, _unfilter(raw, stride, height, bpp)


# {
#   "責務": { "_unfilter": "PNGの行フィルターを戻して画素データを作る" },
#   "処理": ["各行の先頭のフィルター種別を読む", "種別 0 から 4 に従って前の画素と上の行から戻す"],
#   "引数": {
#     "raw": "zlib 展開後のバイト列（行ごとに種別1バイト＋画素）",
#     "stride": "1行の画素のバイト数",
#     "height": "画像の高さ",
#     "bpp": "1画素のバイト数"
#   },
#   "戻り値": { "pixels": "フィルターを戻した画素データ" }
# }
def _unfilter(raw: bytes, stride: int, height: int, bpp: int) -> bytes:
    out = bytearray(height * stride)
    previous = bytearray(stride)
    position = 0
    for row in range(height):
        kind = raw[position]
        line = bytearray(raw[position + 1 : position + 1 + stride])
        position += stride + 1
        if kind == 1:
            for i in range(bpp, stride):
                line[i] = (line[i] + line[i - bpp]) & 0xFF
        elif kind == 2:
            for i in range(stride):
                line[i] = (line[i] + previous[i]) & 0xFF
        elif kind == 3:
            for i in range(stride):
                left = line[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + ((left + previous[i]) >> 1)) & 0xFF
        elif kind == 4:
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                b = previous[i]
                c = previous[i - bpp] if i >= bpp else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                predictor = a if pa <= pb and pa <= pc else (b if pb <= pc else c)
                line[i] = (line[i] + predictor) & 0xFF
        elif kind != 0:
            raise ScreenshotError(f"未知の PNG フィルター種別 {kind} です")
        out[row * stride : (row + 1) * stride] = line
        previous = line
    return bytes(out)


# {
#   "責務": { "is_uniform_png": "PNG の全画素が同じ色かを判定する" },
#   "処理": ["PNG を画素データへ復元する", "左上の1画素の並びを全行と比べる"],
#   "引数": { "path": "判定する PNG のパス" },
#   "戻り値": { "uniform": "全面が単色なら True" }
# }
def is_uniform_png(path: Path) -> bool:
    width, height, bpp, pixels = decode_png(path.read_bytes())
    stride = width * bpp
    expected = pixels[:bpp] * width
    return all(pixels[row * stride : (row + 1) * stride] == expected for row in range(height))


# {
#   "責務": { "run_capture": "Godot で描画し、代表フレームを検査して出力フォルダーへ残す" },
#   "処理": ["作業フォルダーに一時フォルダーを作る", "Godot を --write-movie で起動する", "範囲内のフレームから代表を選ぶ", "0枚または単色の代表があれば失敗にする", "代表フレームを出力フォルダーへ複製する"],
#   "引数": {
#     "godot": "Godot の実行ファイル",
#     "project_dir": "Godot プロジェクトのフォルダー",
#     "output_dir": "代表フレームを残すフォルダー",
#     "work_dir": "一時フォルダーを作る場所（None なら既定の一時フォルダー）",
#     "fps": "固定するフレームレート",
#     "quit_after": "描画するフレーム数",
#     "count": "残す代表フレームの数",
#     "first": "対象にする最初のフレーム番号",
#     "last": "対象にする終わりのフレーム番号（含まない）。None なら上限なし",
#     "game_args": "ゲームへ渡す引数",
#     "timeout": "Godot の実行時間の上限（秒）",
#     "picks": "残すフレーム番号の一覧。None なら count 枚を等間隔に選ぶ"
#   },
#   "戻り値": { "written": "出力したファイルのパスの一覧" }
# }
def run_capture(
    godot: Path,
    project_dir: Path,
    output_dir: Path,
    work_dir: Path | None,
    fps: int,
    quit_after: int,
    count: int,
    first: int,
    last: int | None,
    game_args: list[str],
    timeout: float,
    picks: list[int] | None = None,
) -> list[Path]:
    if work_dir is not None:
        work_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=work_dir) as temp:
        movie_png = Path(temp).resolve() / "f.png"
        command = build_command(godot, project_dir, movie_png, fps, quit_after, game_args)
        try:
            completed = subprocess.run(command, check=False, timeout=timeout)
        except subprocess.TimeoutExpired as error:
            raise ScreenshotError(f"Godot が {timeout} 秒以内に終わりませんでした") from error
        if completed.returncode != 0:
            raise ScreenshotError(f"Godot が終了コード {completed.returncode} で終わりました")
        frames = frames_in_range(list_frames(Path(temp)), first, last)
        if not frames:
            raise ScreenshotError("フレームが1枚も書き出されませんでした")
        selected = (
            frames_by_numbers(frames, picks) if picks else select_representative(frames, count)
        )
        for path in selected:
            if is_uniform_png(path):
                raise ScreenshotError(f"全面が単色のフレームがあります: {path.name}")
        output_dir.mkdir(parents=True, exist_ok=True)
        written: list[Path] = []
        for path in selected:
            target = output_dir / f"frame_{number_of(path):08d}.png"
            shutil.copyfile(path, target)
            written.append(target)
        return written


# {
#   "責務": { "build_parser": "道具の引数定義を作る" },
#   "処理": ["Godot・出力先・描画条件・範囲を受け取る定義を組み立てる"],
#   "引数": {},
#   "戻り値": { "parser": "argparse の引数定義" }
# }
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Godot の代表フレームを PNG として残す（-- の後ろはゲームへ渡す）"
    )
    parser.add_argument("--godot", type=Path, required=True, help="Godot の実行ファイル")
    parser.add_argument("--output-dir", type=Path, required=True, help="PNG を残すフォルダー")
    parser.add_argument(
        "--project", type=Path, default=PROJECT_ROOT / "godot", help="Godot プロジェクト"
    )
    parser.add_argument(
        "--work-dir",
        type=Path,
        default=None,
        help="一時フォルダーの場所（ローカルでは E ドライブを指定する）",
    )
    parser.add_argument(
        "--seed", type=int, default=1, help="ゲームの乱数 seed（--seed としてゲームへ渡す）"
    )
    parser.add_argument("--fps", type=int, default=30, help="固定するフレームレート")
    parser.add_argument("--quit-after", type=int, default=900, help="描画するフレーム数")
    parser.add_argument("--count", type=int, default=12, help="残す代表フレームの数")
    parser.add_argument(
        "--from", dest="first", type=int, default=0, help="対象にする最初のフレーム番号"
    )
    parser.add_argument(
        "--to", dest="last", type=int, default=None, help="対象の終わり（含まない）"
    )
    parser.add_argument(
        "--pick",
        default="",
        help="残すフレーム番号をカンマ区切りで指定（指定時は --count より優先）",
    )
    parser.add_argument("--timeout", type=float, default=900.0, help="Godot の実行時間の上限（秒）")
    return parser


# {
#   "責務": { "main": "引数を読み、撮影を実行して終了コードを返す" },
#   "処理": ["道具の引数とゲームの引数に分ける", "撮影を実行する", "失敗は理由を表示して終了コード1を返す"],
#   "引数": { "argv": "コマンドライン引数（None なら sys.argv）" },
#   "戻り値": { "exit_code": "成功は0、撮影の失敗は1" }
# }
def main(argv: list[str] | None = None) -> int:
    own, extra = split_game_args(list(sys.argv[1:] if argv is None else argv))
    args = build_parser().parse_args(own)
    game_args = ["--seed", str(args.seed), *extra]
    try:
        written = run_capture(
            args.godot,
            args.project,
            args.output_dir,
            args.work_dir,
            args.fps,
            args.quit_after,
            args.count,
            args.first,
            args.last,
            game_args,
            args.timeout,
            parse_picks(args.pick) or None,
        )
    except (ScreenshotError, ValueError) as error:
        print(f"撮影に失敗しました: {error}", file=sys.stderr)
        return 1
    for path in written:
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
