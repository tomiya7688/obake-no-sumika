from __future__ import annotations

import json
from pathlib import Path

from .atomic_write import write_text_atomic
from .character_definition import CARRY_STYLES, CharacterDefinition


# {
#   責務: [
#     CharacterRepository: プロジェクト内のキャラクター定義を読み込み、検証して保存する
#   ]
#   フィールド: [
#     project_root: プロジェクトのルート（解決済み）
#     data_path: キャラクターJSONの場所（プロジェクト内に限る）
#     room_width: 部屋の幅（始点の範囲に使う）
#     room_height: 部屋の高さ（始点の範囲に使う）
#   ]
# }
class CharacterRepository:
    """Load and save editable character definitions inside one project."""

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
        self._require_inside_project(self.data_path)

    # {
    #   責務: [
    #     load: キャラクター定義の一覧をJSONから読み、検証して返す
    #   ]
    #   処理: [
    #     1: schema_version が1か、characters が空でない一覧かを確かめる
    #     2: 各要素を _parse で定義にする
    #     3: id の重複は ValueError にする
    #   ]
    #   引数: []
    #   戻り値: [
    #     definitions: 検証済みのキャラクター定義（順序を保持）
    #   ]
    # }
    def load(self) -> tuple[CharacterDefinition, ...]:
        raw = json.loads(self.data_path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict) or raw.get("schema_version") != 1:
            raise ValueError("Unsupported character schema version")
        raw_characters = raw.get("characters")
        if not isinstance(raw_characters, list) or not raw_characters:
            raise ValueError("characters must be a non-empty list")

        definitions = []
        seen_ids = set()
        for raw_character in raw_characters:
            definition = self._parse(raw_character)
            if definition.id in seen_ids:
                raise ValueError(f"Duplicate character id: {definition.id}")
            definitions.append(definition)
            seen_ids.add(definition.id)
        return tuple(definitions)

    # {
    #   責務: [
    #     save: キャラクター定義の一覧を検証し、JSONへ原子的に保存する
    #   ]
    #   処理: [
    #     1: 空でないことと id の重複を確かめる
    #     2: 各定義を validate で確かめ、保存形式にする
    #     3: write_text_atomic で保存先を置き換える
    #   ]
    #   引数: [
    #     definitions: 保存するキャラクター定義の一覧
    #   ]
    #   戻り値: []
    # }
    def save(self, definitions: list[CharacterDefinition]) -> None:
        if not definitions:
            raise ValueError("At least one character is required")
        seen_ids = set()
        serialized = []
        for definition in definitions:
            if definition.id in seen_ids:
                raise ValueError(f"Duplicate character id: {definition.id}")
            self.validate(definition)
            serialized.append(self._serialize(definition))
            seen_ids.add(definition.id)
        payload = {"schema_version": 1, "characters": serialized}
        write_text_atomic(
            self.data_path,
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        )

    def _parse(self, raw: object) -> CharacterDefinition:
        if not isinstance(raw, dict):
            raise ValueError("Each character must be an object")
        character_id = str(raw.get("id", "")).strip()
        display_name = str(raw.get("display_name", "")).strip()
        if not character_id or not display_name:
            raise ValueError("Character id and display_name are required")
        image = self._resolve_image(raw.get("image"))
        start = raw.get("start_position")
        if not isinstance(start, list) or len(start) != 2:
            raise ValueError(f"start_position must contain x and y: {character_id}")
        definition = CharacterDefinition(
            id=character_id,
            display_name=display_name,
            image=image,
            start_x=self._integer(start[0], "start x", 0, self.room_width),
            start_y=self._integer(start[1], "start y", 0, self.room_height),
            display_height=self._integer(raw.get("display_height"), "display_height", 16, 256),
            personality=self._number(raw.get("personality"), "personality", 0.25, 3.0),
            native_facing=1
            if self._integer(raw.get("native_facing"), "native_facing", -1, 1) >= 0
            else -1,
            bubble_y_offset=self._integer(
                raw.get("bubble_y_offset", 0), "bubble_y_offset", -200, 200
            ),
            behavior_weights=self._behavior_weights(raw.get("behavior_weights", {})),
            carry_style=raw.get("carry_style", "hands"),
        )
        self.validate(definition)
        return definition

    # {
    #   責務: [
    #     validate: 編集された1件のキャラクター定義が保存できる値か確かめる（書き込みはしない）
    #   ]
    #   処理: [
    #     1: id・表示名が空でなく、画像がプロジェクト内に実在するか確かめる
    #     2: 始点・表示高さ・性格・向き・吹き出し位置・行動の重みを範囲内か確かめる
    #     3: carry_style が hands か mouth か確かめる
    #   ]
    #   引数: [
    #     definition: 確かめるキャラクター定義
    #   ]
    #   戻り値: []
    # }
    def validate(self, definition: CharacterDefinition) -> None:
        """Validate one edited definition without writing it."""
        if not definition.id.strip() or not definition.display_name.strip():
            raise ValueError("Character id and display_name are required")
        self._require_inside_project(definition.image.resolve())
        if not definition.image.is_file():
            raise ValueError(f"Character image does not exist: {definition.image}")
        if (
            not 0 <= definition.start_x <= self.room_width
            or not 0 <= definition.start_y <= self.room_height
        ):
            raise ValueError("Character start position is outside the room")
        if not 16 <= definition.display_height <= 256:
            raise ValueError("display_height must be between 16 and 256")
        if not 0.25 <= definition.personality <= 3.0:
            raise ValueError("personality must be between 0.25 and 3.0")
        if definition.native_facing not in (-1, 1):
            raise ValueError("native_facing must be -1 or 1")
        if not -200 <= definition.bubble_y_offset <= 200:
            raise ValueError("bubble_y_offset must be between -200 and 200")
        if definition.carry_style not in CARRY_STYLES:
            raise ValueError("carry_style must be hands or mouth")
        seen_actions = set()
        for action, weight in definition.behavior_weights:
            if not action.strip() or action in seen_actions:
                raise ValueError("behavior_weights action names must be unique and non-empty")
            if not 0.0 <= weight <= 100.0:
                raise ValueError("behavior_weights values must be between 0 and 100")
            seen_actions.add(action)

    def _resolve_image(self, raw_path: object) -> Path:
        if not isinstance(raw_path, str) or not raw_path.strip():
            raise ValueError("Character image must be a non-empty path")
        image = (self.project_root / raw_path).resolve()
        self._require_inside_project(image)
        if not image.is_file():
            raise ValueError(f"Character image does not exist: {raw_path}")
        return image

    def _require_inside_project(self, path: Path) -> None:
        if path != self.project_root and self.project_root not in path.parents:
            raise ValueError(f"Path escapes the project root: {path}")

    def _serialize(self, definition: CharacterDefinition) -> dict[str, object]:
        image = definition.image.resolve().relative_to(self.project_root).as_posix()
        return {
            "id": definition.id,
            "display_name": definition.display_name,
            "image": image,
            "start_position": [definition.start_x, definition.start_y],
            "display_height": definition.display_height,
            "personality": definition.personality,
            "native_facing": definition.native_facing,
            "bubble_y_offset": definition.bubble_y_offset,
            "behavior_weights": dict(definition.behavior_weights),
            "carry_style": definition.carry_style,
        }

    def _behavior_weights(self, raw: object) -> tuple[tuple[str, float], ...]:
        if not isinstance(raw, dict):
            raise ValueError("behavior_weights must be an object")
        weights = []
        for raw_action, raw_weight in raw.items():
            if not isinstance(raw_action, str) or not raw_action.strip():
                raise ValueError("behavior_weights action names must be non-empty strings")
            weights.append(
                (raw_action.strip(), self._number(raw_weight, "behavior weight", 0.0, 100.0))
            )
        return tuple(weights)

    # {"責務": "設定値を範囲内の整数として読み取る",
    #  "処理": "bool と int/float/str 以外を拒否し、整数に変換して範囲を確かめる",
    #  "引数": ["value: JSONから読んだ値", "label: エラー表示の項目名", "minimum: 下限", "maximum: 上限"],
    #  "戻り値": ["範囲内の整数。不正なら ValueError"]}
    @staticmethod
    def _integer(value: object, label: str, minimum: int, maximum: int) -> int:
        if isinstance(value, bool):
            raise ValueError(f"{label} must be an integer")
        if not isinstance(value, (int, float, str)):
            raise ValueError(f"{label} must be an integer")
        try:
            number = int(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{label} must be an integer") from exc
        if number < minimum or number > maximum:
            raise ValueError(f"{label} must be between {minimum} and {maximum}")
        return number

    # {"責務": "設定値を範囲内の数値として読み取る",
    #  "処理": "bool と int/float/str 以外を拒否し、実数に変換して範囲を確かめる",
    #  "引数": ["value: JSONから読んだ値", "label: エラー表示の項目名", "minimum: 下限", "maximum: 上限"],
    #  "戻り値": ["範囲内の実数。不正なら ValueError"]}
    @staticmethod
    def _number(value: object, label: str, minimum: float, maximum: float) -> float:
        if isinstance(value, bool):
            raise ValueError(f"{label} must be a number")
        if not isinstance(value, (int, float, str)):
            raise ValueError(f"{label} must be a number")
        try:
            number = float(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{label} must be a number") from exc
        if number < minimum or number > maximum:
            raise ValueError(f"{label} must be between {minimum} and {maximum}")
        return number
