"""利用者設定を複数のエンジンが同時に書かないための、プロセス間の排他ロック。

ロックは設定ファイル本体ではなく、隣の専用ファイル（settings.json.lock）に掛ける。
本体を開いたままにすると、原子的な差し替え（os.replace）と衝突するため。
"""

from __future__ import annotations

import errno
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import IO

if sys.platform == "win32":
    import msvcrt
else:
    import fcntl

# ロックが取れない時の再試行の間隔
LOCK_RETRY_INTERVAL_SECONDS = 0.02


# {
#   "責務": "1回だけロックを取ろうとし、取れたかを返す。取れない以外の失敗は例外にする",
#   "処理": [
#     "1: Windows は先頭1バイトを LK_NBLCK で掛ける。掛ける前に先頭へ戻る",
#     "2: 他の OS は flock(LOCK_EX | LOCK_NB) を掛ける",
#     "3: 取れない（Windows の EACCES・EDEADLOCK、flock の BlockingIOError）だけ False にする"
#   ],
#   "引数": {"handle": "ロックファイルを開いたハンドル"},
#   "戻り値": "取れたら True、ほかが持っていて取れなければ False",
#   "エラー": "OSError: ロック以外の理由で失敗した場合（そのまま送出する）"
# }
def _try_lock(handle: IO[bytes]) -> bool:
    """Take the lock once; False means another holder has it."""
    if sys.platform == "win32":
        handle.seek(0)
        try:
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            if exc.errno in (errno.EACCES, errno.EDEADLOCK):
                return False
            raise
        return True
    else:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        return True


# {
#   "責務": "取ったロックを解放する",
#   "処理": "Windows は先頭1バイトを解除する。他の OS は flock(LOCK_UN) を掛ける",
#   "引数": {"handle": "ロックを取ったハンドル"},
#   "戻り値": [],
#   "副作用": "ロックを解放する（閉じる処理は呼び出し側の with が行う）"
# }
def _unlock(handle: IO[bytes]) -> None:
    """Release the lock taken by _try_lock."""
    if sys.platform == "win32":
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


# {
#   "責務": "設定ファイルを書く間、ほかのエンジンが同時に書かないように排他ロックを取る",
#   "処理": [
#     "1: settings.json の隣の settings.json.lock を開く（無ければ作る）",
#     "2: ロックを取る。取れなければ 20ms 間隔で再試行し、timeout を過ぎたら日本語の理由の OSError にする",
#     "3: 呼び出し側の処理を実行する。終了時（例外でも）にロックを解放して閉じる",
#     "4: ロックファイルは消さない。消すと、古いファイルをロックしているプロセスと新しいファイルをロックするプロセスが同時に入れてしまうため"
#   ],
#   "引数": {
#     "path": "保護する設定ファイルのパス（ロックはその隣の .lock に掛ける）",
#     "timeout": "ロックを待つ秒数（既定 2.0 秒）"
#   },
#   "戻り値": "with の中で何も返さない（コンテキストマネージャー）",
#   "副作用": "ロックファイルを作る。ロックを持つ間、ほかのプロセスの保存を待たせる",
#   "エラー": [
#     "OSError: 時間内にロックが取れない時（「ほかのエンジンが設定を保存中です」）",
#     "OSError: ロックファイルを開けない等、ロック以外の失敗（そのまま送出する）"
#   ]
# }
@contextmanager
def exclusive_lock(path: Path, timeout: float = 2.0) -> Iterator[None]:
    """Hold an exclusive cross-process lock for the settings file at path."""
    lock_path = path.with_name(f"{path.name}.lock")
    deadline = time.monotonic() + timeout
    # 読み書きどちらでも開ける形で作る（中身は使わない。プロセスが落ちても OS が解放する）
    with open(lock_path, "a+b") as handle:
        while not _try_lock(handle):
            if time.monotonic() >= deadline:
                raise OSError(
                    "ほかのエンジンが設定を保存中です。少し待ってから、もう一度操作してください"
                )
            time.sleep(LOCK_RETRY_INTERVAL_SECONDS)
        try:
            yield
        finally:
            _unlock(handle)
