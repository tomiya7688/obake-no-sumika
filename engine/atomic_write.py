"""保存先を途中の内容で読ませないための、一時ファイル経由の書き込み。"""

from __future__ import annotations

import os
import stat
import tempfile
import time
from pathlib import Path

# 置き換えを断られた時の再試行。読み手がファイルを閉じるまでの短い間だけ待つ
REPLACE_RETRY_SECONDS = 0.5
REPLACE_RETRY_INTERVAL_SECONDS = 0.02


# {
#   責務: [
#     write_text_atomic: テキストを同じフォルダーの一時ファイルに書き、置き換えで保存先へ差し替える
#   ]
#   処理: [
#     1: 保存先と同じフォルダーに、名前の重ならない一時ファイルを作る
#     2: 一時ファイルへ text を書く（改行・エンコードは Path.write_text と同じ）
#     3: 保存先が既にあれば権限を引き継ぎ、os.replace で差し替える。
#        PermissionError（Windowsで別の処理が開いている時など）だけは20ms間隔で最大0.5秒再試行する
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
#     OSError などの書き込み・置き換えの失敗は、そのまま送出する。
#     PermissionError は再試行の時間内に成功しなければ送出し、元のファイルは残る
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
        _replace_with_retry(temporary, path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


# {
#   責務: [
#     _replace_with_retry: 保存先が一時的に開かれていても置き換えられるようにする
#   ]
#   処理: [
#     1: os.replace を試し、PermissionError なら短く待って再試行する
#     2: 期限を過ぎたら最後の PermissionError を送出する。他の例外は再試行しない
#   ]
#   引数: [
#     source: 差し替えに使う一時ファイル
#     target: 保存先のファイル
#   ]
#   戻り値: []
# }
def _replace_with_retry(source: Path, target: Path) -> None:
    deadline = time.monotonic() + REPLACE_RETRY_SECONDS
    while True:
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if time.monotonic() >= deadline:
                raise
        time.sleep(REPLACE_RETRY_INTERVAL_SECONDS)
