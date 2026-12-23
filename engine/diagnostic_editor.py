from __future__ import annotations

from .project_diagnostics import Diagnostic
from .project_manifest import ProjectManifest


# {
#   責務: [
#     editor_id_for_diagnostic: 診断のファイルを直せるエディターのIDを、画面に依存せず返す
#   ]
#   処理: [
#     1: 診断にファイルが無ければ対応なし（None）
#     2: 診断のファイルをプロジェクトルートから解決する
#     3: エディターを定義順に見て、edits のキーが指す内容のファイルが同じものを選ぶ
#   ]
#   引数: [
#     manifest: 読込済みのプロジェクト定義（editors と content を使う）
#     diagnostic: 対応先を調べる診断1件
#   ]
#   戻り値: [
#     editor_id: 対応するエディターのID。対応が無ければ None
#   ]
#   副作用: [
#     なし（ファイルを読まず、書き換えない）
#   ]
# }
def editor_id_for_diagnostic(manifest: ProjectManifest, diagnostic: Diagnostic) -> str | None:
    if not diagnostic.file:
        return None
    target = (manifest.root / diagnostic.file).resolve()
    for editor in manifest.editors:
        for key in editor.edits:
            path = manifest.content.get(key)
            if path is not None and path == target:
                return editor.id
    return None
