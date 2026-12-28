from __future__ import annotations

from dataclasses import dataclass


# {
#   責務: [
#     ConversationDefinition: 会話1件（重みつきの段階の列）を表す
#   ]
#   フィールド: [
#     weight: 選ばれやすさの重み
#     steps: 段階の列（say・move・take・put・eat・event のいずれか）
#   ]
# }
@dataclass(frozen=True)
class ConversationDefinition:
    """One weighted sequence of speech, movement, object, and event steps."""

    weight: float
    steps: tuple[dict[str, str], ...]
