"""テストが利用者の実設定を読み書きしないよう、保存先を一時フォルダーへ向ける（テスト補助）。"""

from __future__ import annotations

import atexit
import os
import shutil
import tempfile
from pathlib import Path

SETTINGS_ENV = "OBAKE_ENGINE_SETTINGS"


# {
#   "責務": "このプロセスの利用者設定の保存先を、使い捨ての一時フォルダーに向ける",
#   "処理": "一時フォルダーを作り、環境変数 OBAKE_ENGINE_SETTINGS をその中の settings.json に設定する。終了時に一時フォルダーを消す",
#   "引数": [],
#   "戻り値": ["一時フォルダー内の settings.json のパス"],
#   "副作用": "環境変数を書き換える。一時フォルダーを作る"
# }
def isolate_user_settings() -> Path:
    """Point the settings file at a temporary folder for this test process."""
    folder = Path(tempfile.mkdtemp(prefix="obake-settings-test-"))
    atexit.register(shutil.rmtree, folder, ignore_errors=True)
    path = folder / "settings.json"
    os.environ[SETTINGS_ENV] = str(path)
    return path


ISOLATED_SETTINGS = isolate_user_settings()
