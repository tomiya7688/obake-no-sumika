from __future__ import annotations

import json
import re
from pathlib import Path

from .atomic_write import write_text_atomic
from .placement_definition import PlacementDefinition


# {
#   責務: [
#     normalize_tag: タグを、前後の空白を除き途中の空白を _ にまとめた形にする
#   ]
#   処理: [
#     1: 前後の空白を除く
#     2: 途中の空白の連なりを _ に置き換える
#   ]
#   引数: [
#     tag: 正規化前のタグ
#   ]
#   戻り値: [
#     normalized: 正規化したタグ
#   ]
# }
def normalize_tag(tag: str) -> str:
    """Normalize editable tags without hiding their meaning in JSON."""
    return re.sub(r"\s+", "_", tag.strip())


# {
#   責務: [
#     PlacementRepository: 部屋の配置物を読み込み、原子的に保存する
#   ]
#   フィールド: [
#     project_root: プロジェクトのルート
#     data_path: 配置物JSONの場所（プロジェクト内に限る）
#     room_width: 部屋の幅（座標の範囲に使う）
#     room_height: 部屋の高さ（座標の範囲に使う）
#   ]
# }
class PlacementRepository:
    """Load and atomically save room object placements."""

    def __init__(
        self,
        project_root: Path,
        data_path: Path,
        room_size: tuple[int, int],
    ) -> None:
        self.project_root = project_root.resolve()
        self.data_path = data_path.resolve()
        self.room_width, self.room_height = room_size
        if self.room_width <= 0 or self.room_height <= 0:
            raise ValueError("Room size must be positive")
        self._inside_project(self.data_path)

    # {
    #   責務: [
    #     load: 配置物の一覧を読み、壊れた項目・重複を捨てて返す（寛容な読み込み）
    #   ]
    #   処理: [
    #     1: 読めない、または objects が無ければ空を返す
    #     2: 各項目を _parse で検証し、失敗・id重複・タグ重複は捨てる
    #     3: 残りを順序どおり定義にする
    #   ]
    #   引数: []
    #   戻り値: [
    #     placements: 検証済みの配置物（順序を保持）
    #   ]
    # }
    def load(self) -> tuple[PlacementDefinition, ...]:
        try:
            raw = json.loads(self.data_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return ()
        if not isinstance(raw, dict) or not isinstance(raw.get("objects"), list):
            return ()
        definitions = []
        seen_ids = set()
        seen_tags = set()
        for raw_item in raw["objects"]:
            try:
                definition = self._parse(raw_item)
            except (TypeError, ValueError):
                continue
            if definition.id in seen_ids:
                continue
            if definition.tag and definition.tag in seen_tags:
                continue
            definitions.append(definition)
            seen_ids.add(definition.id)
            if definition.tag:
                seen_tags.add(definition.tag)
        return tuple(definitions)

    # {
    #   責務: [
    #     load_problems: load が捨てる内容を厳格な規則で一覧にする（診断用）
    #   ]
    #   処理: [
    #     1: 読込・JSON・objects の形を確かめる
    #     2: 各項目を検証し、id とタグの重複と失敗理由を配置番号つきで集める
    #   ]
    #   引数: []
    #   戻り値: [
    #     problems: 問題の説明の一覧（問題が無ければ空）
    #   ]
    # }
    def load_problems(self) -> list[str]:
        """List what the tolerant load() would silently drop (strict diagnosis)."""
        try:
            text = self.data_path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return []
        except OSError as exc:
            return [f"読み込めません: {exc}"]
        try:
            raw = json.loads(text)
        except ValueError as exc:
            return [f"JSONとして読み込めません: {exc}"]
        if not isinstance(raw, dict) or not isinstance(raw.get("objects"), list):
            return ["objects 配列がありません"]
        problems = []
        seen_ids = set()
        seen_tags = set()
        for index, raw_item in enumerate(raw["objects"], 1):
            try:
                definition = self._parse(raw_item)
            except (TypeError, ValueError) as exc:
                problems.append(f"配置{index}: {exc}")
                continue
            if definition.id in seen_ids:
                problems.append(f"配置{index}: id が重複しています ({definition.id})")
                continue
            if definition.tag and definition.tag in seen_tags:
                problems.append(f"配置{index}: tag が重複しています ({definition.tag})")
                continue
            seen_ids.add(definition.id)
            if definition.tag:
                seen_tags.add(definition.tag)
        return problems

    # {
    #   責務: [
    #     load_editable: 編集画面用に、配置物を保存形式の辞書の一覧にする
    #   ]
    #   処理: [
    #     1: load で配置物を読む
    #     2: 各配置物を保存形式の辞書にする
    #   ]
    #   引数: []
    #   戻り値: [
    #     editable: 保存形式の辞書の一覧
    #   ]
    # }
    def load_editable(self) -> list[dict[str, object]]:
        return [self._serialize(definition) for definition in self.load()]

    # {
    #   責務: [
    #     save_editable: 編集画面の配置物を厳格に検証し、原子的に保存する
    #   ]
    #   処理: [
    #     1: 各項目を _parse で検証する
    #     2: id とタグが重複していないか確かめる
    #     3: objects の形で write_text_atomic により保存する
    #   ]
    #   引数: [
    #     editable: 編集画面の配置物の辞書の一覧
    #   ]
    #   戻り値: []
    # }
    def save_editable(self, editable: list[dict[str, object]]) -> None:
        definitions = [self._parse(raw_item) for raw_item in editable]
        ids = [definition.id for definition in definitions]
        if len(ids) != len(set(ids)):
            raise ValueError("Placement ids must be unique")
        tags = [definition.tag for definition in definitions if definition.tag]
        if len(tags) != len(set(tags)):
            raise ValueError("Placement tags must be unique")
        payload = {"objects": [self._serialize(definition) for definition in definitions]}
        write_text_atomic(
            self.data_path,
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        )

    # {
    #   責務: [
    #     tags: 配置物に付いたタグを名前順に返す
    #   ]
    #   処理: [
    #     1: load の配置物から、空でないタグを集める
    #     2: 名前順に並べる
    #   ]
    #   引数: []
    #   戻り値: [
    #     tags: 並んだタグの一覧
    #   ]
    # }
    def tags(self) -> list[str]:
        return sorted(definition.tag for definition in self.load() if definition.tag)

    def _parse(self, raw: object) -> PlacementDefinition:
        if not isinstance(raw, dict):
            raise ValueError("Each placement must be an object")
        placement_id = str(raw.get("id", "")).strip()
        name = str(raw.get("name", "object")).strip() or "object"
        if not placement_id:
            raise ValueError("Placement id is required")
        image = self._project_path(raw.get("image"), must_exist=True)
        raw_source = raw.get("source")
        source = (
            self._project_path(raw_source, must_exist=False)
            if isinstance(raw_source, str) and raw_source.strip()
            else None
        )
        visible = raw.get("visible", True)
        if not isinstance(visible, bool):
            raise ValueError("Placement visible must be boolean")
        return PlacementDefinition(
            id=placement_id,
            name=name,
            image=image,
            source=source,
            tag=normalize_tag(str(raw.get("tag", ""))),
            x=self._integer(raw.get("x"), "x", 0, self.room_width),
            y=self._integer(raw.get("y"), "y", 0, self.room_height),
            width=self._integer(raw.get("width"), "width", 4, 512),
            visible=visible,
        )

    def _project_path(self, raw_path: object, must_exist: bool) -> Path:
        if not isinstance(raw_path, str) or not raw_path.strip():
            raise ValueError("Placement path must be a non-empty string")
        path = (self.project_root / raw_path).resolve()
        self._inside_project(path)
        if must_exist and not path.is_file():
            raise ValueError(f"Placement image does not exist: {raw_path}")
        return path

    def _inside_project(self, path: Path) -> None:
        if path != self.project_root and self.project_root not in path.parents:
            raise ValueError(f"Path escapes the project root: {path}")

    def _serialize(self, definition: PlacementDefinition) -> dict[str, object]:
        result: dict[str, object] = {
            "id": definition.id,
            "name": definition.name,
            "image": definition.image.relative_to(self.project_root).as_posix(),
            "x": definition.x,
            "y": definition.y,
            "width": definition.width,
            "visible": definition.visible,
        }
        if definition.source is not None:
            result["source"] = definition.source.relative_to(self.project_root).as_posix()
        if definition.tag:
            result["tag"] = definition.tag
        return result

    @staticmethod
    def _integer(value: object, label: str, minimum: int, maximum: int) -> int:
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(f"{label} must be an integer")
        if value < minimum or value > maximum:
            raise ValueError(f"{label} must be between {minimum} and {maximum}")
        return value
