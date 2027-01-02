from __future__ import annotations

import json
import re
from pathlib import Path
from typing import cast

from PIL import Image

from engine.atomic_write import replace_with_retry


# {
#   責務: [
#     safe_object_stem: オブジェクト名から、読みやすく安全なファイル名の語幹を作る
#   ]
#   処理: [
#     1: 英数字・かな・漢字・_ と - 以外の並びを _ に置き換える
#     2: 前後の _ と . を取り除く
#     3: 空になったら object にする
#   ]
#   引数: [
#     name: オブジェクトの名前
#   ]
#   戻り値: [
#     stem: ファイル名に使える語幹
#   ]
# }
def safe_object_stem(name: str) -> str:
    """Create a readable filename stem for an editable object."""
    cleaned = re.sub(r"[^0-9A-Za-zぁ-んァ-ヶ一-龠々ー_-]+", "_", name.strip())
    return cleaned.strip("_.") or "object"


# {
#   責務: [
#     PixelObjectRepository: 透過PNGの書き出しと、編集用のピクセル元データの保存・読込を担当する
#   ]
#   フィールド: [
#     project_root: プロジェクトのルート
#     object_dir: オブジェクト画像の保存先（プロジェクト内に限る）
#     canvas_sizes: 許可するキャンバスの大きさ
#     export_size: 書き出すPNGの大きさ
#   ]
# }
class PixelObjectRepository:
    """Persist transparent PNG exports and their editable pixel sources."""

    def __init__(
        self,
        project_root: Path,
        object_dir: Path,
        canvas_sizes: tuple[int, ...],
        export_size: int,
    ) -> None:
        self.project_root = project_root.resolve()
        self.object_dir = object_dir.resolve()
        self.canvas_sizes = canvas_sizes
        self.export_size = export_size
        self._inside_project(self.object_dir)

    # {
    #   責務: [
    #     paths_for: オブジェクト名から PNG と元データ（.source.json）のパスを決める
    #   ]
    #   処理: [
    #     1: safe_object_stem で語幹を作る
    #     2: object_dir の中の .png と .source.json のパスにする
    #   ]
    #   引数: [
    #     name: オブジェクトの名前
    #   ]
    #   戻り値: [
    #     paths: (PNGのパス, 元データのパス) の組
    #   ]
    # }
    def paths_for(self, name: str) -> tuple[Path, Path]:
        stem = safe_object_stem(name)
        return (
            self.object_dir / f"{stem}.png",
            self.object_dir / f"{stem}.source.json",
        )

    # {
    #   責務: [
    #     save: ピクセルの絵を透過PNGと元データとして保存する
    #   ]
    #   処理: [
    #     1: image_from_pixels で検証して画像にし、書き出しの大きさへ最近傍で拡大縮小する
    #     2: 一時ファイルに PNG と元データを書く
    #     3: 両方を置き換えて保存先にする（起動中の内容の読み直しが開いている瞬間は replace_with_retry で再試行する）
    #   ]
    #   引数: [
    #     name: オブジェクトの名前
    #     canvas_size: キャンバスの大きさ
    #     pixels: 行ごとの色（#RRGGBB か None）
    #   ]
    #   戻り値: [
    #     paths: (PNGのパス, 元データのパス) の組
    #   ]
    # }
    def save(
        self,
        name: str,
        canvas_size: int,
        pixels: list[list[str | None]],
    ) -> tuple[Path, Path]:
        image = self.image_from_pixels(canvas_size, pixels).resize(
            (self.export_size, self.export_size),
            Image.Resampling.NEAREST,
        )
        self.object_dir.mkdir(parents=True, exist_ok=True)
        png_path, source_path = self.paths_for(name)
        temporary_png = png_path.with_suffix(".tmp.png")
        temporary_source = source_path.with_suffix(source_path.suffix + ".tmp")
        image.save(temporary_png, "PNG")
        temporary_source.write_text(
            json.dumps(
                {"canvas_size": canvas_size, "pixels": pixels},
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        replace_with_retry(temporary_png, png_path)
        replace_with_retry(temporary_source, source_path)
        return png_path, source_path

    # {
    #   責務: [
    #     load: 元データ（.source.json）を読み、検証して返す
    #   ]
    #   処理: [
    #     1: プロジェクト内のパスか、JSONがオブジェクトかを確かめる
    #     2: image_from_pixels で大きさと色を検証する
    #   ]
    #   引数: [
    #     source_path: 元データのパス
    #   ]
    #   戻り値: [
    #     result: (キャンバスの大きさ, 行ごとの色) の組
    #   ]
    # }
    def load(self, source_path: Path) -> tuple[int, list[list[str | None]]]:
        source_path = source_path.resolve()
        self._inside_project(source_path)
        raw = json.loads(source_path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("Object source must be an object")
        canvas_size = raw.get("canvas_size")
        pixels = raw.get("pixels")
        self.image_from_pixels(canvas_size, pixels)
        return cast(int, canvas_size), cast(list[list[str | None]], pixels)

    # {
    #   責務: [
    #     image_from_pixels: ピクセルの色の並びを RGBA 画像にする（検証を含む）
    #   ]
    #   処理: [
    #     1: キャンバスの大きさと行・列の数を確かめる
    #     2: None は透明、#RRGGBB は不透明の色にする
    #     3: 形式に合わない色は ValueError にする
    #   ]
    #   引数: [
    #     canvas_size: キャンバスの大きさ
    #     pixels: 行ごとの色
    #   ]
    #   戻り値: [
    #     image: RGBA のPIL画像
    #   ]
    # }
    def image_from_pixels(
        self,
        canvas_size: object,
        pixels: object,
    ) -> Image.Image:
        if canvas_size not in self.canvas_sizes or not isinstance(canvas_size, int):
            raise ValueError("Unsupported object canvas size")
        if not isinstance(pixels, list) or len(pixels) != canvas_size:
            raise ValueError("Object pixel rows do not match canvas size")
        image = Image.new("RGBA", (canvas_size, canvas_size), (0, 0, 0, 0))
        rgba = []
        for row in pixels:
            if not isinstance(row, list) or len(row) != canvas_size:
                raise ValueError("Object pixel columns do not match canvas size")
            for value in row:
                if value is None:
                    rgba.append((0, 0, 0, 0))
                    continue
                if not isinstance(value, str) or not re.fullmatch(r"#[0-9A-Fa-f]{6}", value):
                    raise ValueError("Object colors must use #RRGGBB")
                rgba.append(
                    (
                        int(value[1:3], 16),
                        int(value[3:5], 16),
                        int(value[5:7], 16),
                        255,
                    )
                )
        image.putdata(rgba)
        return image

    # {
    #   責務: [
    #     library_images: ライブラリに出すPNGの一覧を、保存先と追加分から集める
    #   ]
    #   処理: [
    #     1: 保存先の .png を集める
    #     2: 追加の画像のうち、プロジェクト内で実在する .png を加える
    #     3: 名前順に並べる
    #   ]
    #   引数: [
    #     extra_images: 追加で出す画像のパス
    #   ]
    #   戻り値: [
    #     images: 重複なしで並んだPNGのパス
    #   ]
    # }
    def library_images(self, extra_images: list[Path]) -> list[Path]:
        self.object_dir.mkdir(parents=True, exist_ok=True)
        paths = {path.resolve() for path in self.object_dir.glob("*.png")}
        for path in extra_images:
            resolved = path.resolve()
            self._inside_project(resolved)
            if resolved.suffix.lower() == ".png" and resolved.is_file():
                paths.add(resolved)
        return sorted(paths, key=lambda path: (path.stem, path.as_posix()))

    # {
    #   責務: [
    #     source_for_image: PNG の隣にある元データ（.source.json）のパスを返す
    #   ]
    #   処理: [
    #     1: プロジェクト内のパスか確かめる
    #     2: 同じ名前で .source.json に変えたパスにする
    #   ]
    #   引数: [
    #     image_path: PNGのパス
    #   ]
    #   戻り値: [
    #     source_path: 元データのパス
    #   ]
    # }
    def source_for_image(self, image_path: Path) -> Path:
        image_path = image_path.resolve()
        self._inside_project(image_path)
        return image_path.with_name(f"{image_path.stem}.source.json")

    def _inside_project(self, path: Path) -> None:
        if path != self.project_root and self.project_root not in path.parents:
            raise ValueError(f"Path escapes the project root: {path}")
