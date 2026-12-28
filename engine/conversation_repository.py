from __future__ import annotations

import json
from pathlib import Path

from .atomic_write import write_text_atomic
from .conversation_definition import ConversationDefinition
from .placement_repository import normalize_tag


# {
#   責務: [
#     ConversationRepository: 会話デッキを正規化して読み、原子的に保存する
#   ]
#   フィールド: [
#     data_path: 会話JSONの場所
#     speaker_ids: 有効な話者IDの一覧
#     actor_ids: 有効な行為者IDの一覧
#     event_ids: 有効なイベントIDの一覧
#   ]
# }
class ConversationRepository:
    """Normalize, load, and atomically save a conversation deck."""

    def __init__(
        self,
        data_path: Path,
        speaker_ids: tuple[str, ...],
        actor_ids: tuple[str, ...],
        event_ids: tuple[str, ...],
    ) -> None:
        self.data_path = data_path.resolve()
        self.speaker_ids = speaker_ids
        self.actor_ids = actor_ids
        self.event_ids = event_ids

    # {
    #   責務: [
    #     load: 会話の一覧をJSONから読み、正規化して返す（壊れた項目は黙って捨てる寛容な読み込み）
    #   ]
    #   処理: [
    #     1: 読めない、または配列でなければ空を返す
    #     2: 各項目を寛容な規則で _parse_entry にかける
    #     3: 正規化できない項目は捨てる
    #   ]
    #   引数: []
    #   戻り値: [
    #     conversations: 正規化済みの会話定義（順序を保持）
    #   ]
    # }
    def load(self) -> tuple[ConversationDefinition, ...]:
        try:
            raw = json.loads(self.data_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return ()
        if not isinstance(raw, list):
            return ()
        definitions = []
        for raw_item in raw:
            definition = self._parse_entry(raw_item, strict=False)
            if definition is not None:
                definitions.append(definition)
        return tuple(definitions)

    # {
    #   責務: [
    #     load_problems: load が黙って捨てる内容を、厳格な規則で一覧にする（診断用）
    #   ]
    #   処理: [
    #     1: ファイルの読込・JSON・最上位が配列かを確かめる
    #     2: 各項目を厳格に検証し、失敗理由を会話番号つきで集める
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
        if not isinstance(raw, list):
            return ["最上位が会話の配列ではありません"]
        problems = []
        for index, raw_item in enumerate(raw, 1):
            try:
                self._parse_entry(raw_item, strict=True)
            except ValueError as exc:
                problems.append(f"会話{index}: {exc}")
        return problems

    # {
    #   責務: [
    #     load_editable: 編集画面用に、正規化した会話を保存形式の辞書の一覧にする
    #   ]
    #   処理: [
    #     1: load で会話を読む
    #     2: 各会話を保存形式の辞書にする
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
    #     save_editable: 編集画面の会話を厳格に検証し、原子的に保存する
    #   ]
    #   処理: [
    #     1: 空でないことを確かめる
    #     2: 各項目を厳格に検証する（不正なら保存しない）
    #     3: 保存形式のJSONを write_text_atomic で書く
    #   ]
    #   引数: [
    #     editable: 編集画面の会話の辞書の一覧
    #   ]
    #   戻り値: []
    # }
    def save_editable(self, editable: list[dict[str, object]]) -> None:
        if not editable:
            raise ValueError("At least one conversation is required")
        definitions = []
        for index, raw_item in enumerate(editable, 1):
            definition = self._parse_entry(raw_item, strict=True)
            if definition is None:
                raise ValueError(f"Conversation {index} is invalid")
            definitions.append(definition)
        payload = [self._serialize(definition) for definition in definitions]
        write_text_atomic(
            self.data_path,
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        )

    # {"責務": "会話の段階1件を実行できる形にそろえる",
    #  "処理": "種類ごとに必須項目を確認し、台詞の空白をまとめ、対象タグを配置物と同じ規則で整える",
    #  "引数": ["raw: JSONから読んだ段階"], "戻り値": ["正規化した段階。不正ならNone"]}
    def normalize_step(self, raw: object) -> dict[str, str] | None:
        if not isinstance(raw, dict):
            return None
        step_type = str(raw.get("type", "say"))
        if step_type == "say":
            speaker = str(raw.get("speaker", self.speaker_ids[0] if self.speaker_ids else ""))
            text = " ".join(str(raw.get("text", "")).split())
            if speaker in self.speaker_ids and text:
                return {"type": "say", "speaker": speaker, "text": text}
        elif step_type in ("move", "take", "put", "eat"):
            actor = str(raw.get("actor", self.actor_ids[0] if self.actor_ids else ""))
            tag = normalize_tag(str(raw.get("tag", "")))
            if actor in self.actor_ids and tag:
                return {"type": step_type, "actor": actor, "tag": tag}
        elif step_type == "event":
            event_id = str(raw.get("event", ""))
            if event_id in self.event_ids:
                return {"type": "event", "event": event_id}
        return None

    def _parse_entry(self, raw: object, strict: bool) -> ConversationDefinition | None:
        if not isinstance(raw, dict):
            if strict:
                raise ValueError("Each conversation must be an object")
            return None
        if isinstance(raw.get("steps"), list):
            raw_steps = raw["steps"]
        else:
            raw_steps = self._legacy_steps(raw)
        steps = []
        for raw_step in raw_steps:
            step = self.normalize_step(raw_step)
            if step is None:
                if strict:
                    raise ValueError("Conversation contains an invalid step")
                continue
            steps.append(step)
        if not steps:
            if strict:
                raise ValueError("Conversation must contain at least one step")
            return None
        try:
            if isinstance(raw.get("weight", 1), bool):
                raise TypeError
            weight = float(raw.get("weight", 1))
        except (TypeError, ValueError) as exc:
            if strict:
                raise ValueError("Conversation weight must be a number") from exc
            weight = 1.0
        weight = max(1.0, min(999.0, weight))
        return ConversationDefinition(weight, tuple(steps))

    def _legacy_steps(self, raw: dict[str, object]) -> list[dict[str, str]]:
        steps = []
        for speaker in self.speaker_ids:
            text = " ".join(str(raw.get(speaker, "")).split())
            if text:
                steps.append({"type": "say", "speaker": speaker, "text": text})
        event_id = str(raw.get("event", ""))
        if event_id in self.event_ids:
            steps.append({"type": "event", "event": event_id})
        return steps

    @staticmethod
    def _serialize(definition: ConversationDefinition) -> dict[str, object]:
        weight = int(definition.weight) if definition.weight.is_integer() else definition.weight
        return {
            "weight": weight,
            "steps": [dict(step) for step in definition.steps],
        }
