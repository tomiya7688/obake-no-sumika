from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


# {
#   責務: [
#     EditorDefinition: エンジンのプロジェクトが公開する編集画面1件の定義（ID・表示名・スクリプト・直せる内容）を表す
#   ]
#   フィールド: [
#     id: エディターの一意なID（起動や対応付けに使う）
#     label: 統合画面のボタンに出す表示名
#     script: エディターを起動するスクリプトのパス（プロジェクトルート内）
#     edits: このエディターが直せる内容のキー（content のキー）の一覧。省略時は空
#   ]
# }
@dataclass(frozen=True)
class EditorDefinition:
    """One editor exposed by an engine project."""

    id: str
    label: str
    script: Path
    edits: tuple[str, ...] = ()
