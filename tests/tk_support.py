"""Tkinter の有無による GUI テストの skip を一箇所にまとめる（テスト補助）。"""

from __future__ import annotations

import unittest

from tests.user_settings_support import ISOLATED_SETTINGS  # noqa: F401  利用者設定を一時フォルダーへ向ける

# {
#   "責務": "Tkinter を import できるかを判定し、GUI テストの skip 理由の文言を共有する",
#   "処理": "モジュール読込時に import tkinter を1回試み、結果を HAS_TK に入れる",
#   "フィールド": {
#     "HAS_TK": "tkinter を import できれば True。ImportError のときだけ False",
#     "TK_SKIP_REASON": "GUI テストを skip するときに表示する理由文"
#   },
#   "補足": "例外は ImportError だけを捕まえる。Tk() の失敗（TclError）は各テストの skipTest が扱う"
# }
try:
    import tkinter  # noqa: F401

    HAS_TK = True
except ImportError:
    HAS_TK = False

TK_SKIP_REASON = "Tkinter が無い環境のため GUI テストを skip"


# {
#   "責務": "GUI モジュールを import する前に呼び、Tkinter が無ければモジュールを skip する",
#   "処理": "HAS_TK が False なら unittest.SkipTest を送出する。True なら何もしない",
#   "引数": [],
#   "戻り値": [],
#   "エラー": "Tkinter が無い場合に unittest.SkipTest（unittest が skip として数える）"
# }
def require_tk() -> None:
    if not HAS_TK:
        raise unittest.SkipTest(TK_SKIP_REASON)
