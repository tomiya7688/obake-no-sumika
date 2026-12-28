from __future__ import annotations

from dataclasses import dataclass


# {
#   責務: [
#     EventDefinition: 会話から選べるイベント1件の情報を表す
#   ]
#   フィールド: [
#     id: イベントID
#     label: 表示名
#     terminal: true なら、このイベントで会話を終える
#     required_tag: このイベントに必要な配置物のタグ（不要なら None）
#   ]
# }
@dataclass(frozen=True)
class EventDefinition:
    """Metadata for one event that can be selected by a conversation."""

    id: str
    label: str
    terminal: bool
    required_tag: str | None
