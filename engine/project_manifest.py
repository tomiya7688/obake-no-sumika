from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .editor_definition import EditorDefinition


# {
#   責務: [
#     ProjectManifest: 検証済みのエンジンプロジェクトのパスと名前を持つ
#   ]
#   フィールド: [
#     schema_version: マニフェストの版
#     name: プロジェクト名
#     project_type: プロジェクトの種類（省略時は standard）
#     root: プロジェクトのフォルダー
#     entrypoint: 起動するゲームのファイル
#     editors: エディター定義の一覧
#     content: 名前つきコンテンツのパス
#     content_manifest: 外部のコンテンツ用マニフェスト（無ければ None）
#   ]
# }
@dataclass(frozen=True)
class ProjectManifest:
    """Validated paths and metadata for one engine project."""

    schema_version: int
    name: str
    project_type: str
    root: Path
    entrypoint: Path
    editors: tuple[EditorDefinition, ...]
    content: dict[str, Path]
    content_manifest: Path | None = None

    # {
    #   責務: [
    #     editor: IDでエディター定義を1件取り出す
    #   ]
    #   処理: [
    #     1: editors を先頭から比べ、id が一致するものを返す
    #     2: 無ければ KeyError にする
    #   ]
    #   引数: [
    #     editor_id: エディターのID
    #   ]
    #   戻り値: [
    #     editor: 見つかったエディター定義
    #   ]
    # }
    def editor(self, editor_id: str) -> EditorDefinition:
        for editor in self.editors:
            if editor.id == editor_id:
                return editor
        raise KeyError(f"Unknown editor id: {editor_id}")
