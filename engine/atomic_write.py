"""保存先を途中の内容で読ませないための、一時ファイル経由の書き込み。"""

from __future__ import annotations

import os
import stat
import tempfile
from pathlib import Path


# {
#   責務: [
#     write_text_atomic: テキストを同じフォルダーの一時ファイルに書き、置き換えで保存先へ差し替える
#   ]
#   処理: [
#     1: 保存先と同じフォルダーに、名前の重ならない一時ファイルを作る
#     2: 一時ファイルへ text を書く（改行・エンコードは Path.write_text と同じ）
#     3: 保存先が既にあれば権限を引き継ぎ、os.replace で差し替える
#     4: 途中で失敗したら一時ファイルを消して例外をそのまま送出する
#   ]
#   引数: [
#     path: 保存先のファイル
#     text: 書き込む内容
#     encoding: 文字コード（既定はUTF-8）
#   ]
#   戻り値: []
#   副作用: [
#     保存先を差し替える。一時ファイルを1つ作り、成功・失敗のどちらでも残さない
#   ]
#   エラー: [
#     OSError などの書き込み・置き換えの失敗は、そのまま送出する
#   ]
# }
def write_text_atomic(path: Path, text: str, encoding: str = "utf-8") -> None:
    descriptor, temporary_name = tempfile.mkstemp(
        dir=path.parent, prefix=f".{path.name}.", suffix=".tmp"
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding=encoding) as handle:
            handle.write(text)
        if path.exists():
            os.chmod(temporary, stat.S_IMODE(path.stat().st_mode))
        os.replace(temporary, path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
