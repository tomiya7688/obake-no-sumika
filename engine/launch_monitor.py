from __future__ import annotations

import tkinter as tk
from collections.abc import Callable
from tkinter import messagebox

from .process_launcher import LaunchedProcess

# 起動したプロセスの終了を確かめる間隔（ミリ秒）
LAUNCH_POLL_MS = 150


# {
#   "責務": "起動したゲーム・エディター・プレイテストの終了監視と、ワーカーの完了確認の予約を1か所で管理し、画面を閉じる時にまとめて取り消す",
#   "フィールド": [
#     "root: 親のTkウィンドウ",
#     "status: 状態表示の変数（終了・異常終了の文言を出す）",
#     "_launch_poll_ids: 起動の終了確認と、Godot準備の確認の予約ID",
#     "_state_poll_ids: プレイテストの開始・停止の完了確認と、状態表示の定期確認の予約ID"
#   ]
# }
class LaunchMonitor:
    """Watch launched child processes and cancel pending checks with the window."""

    # {
    #   "責務": "監視の入れ物を作り、予約IDの集合を空で持つ",
    #   "処理": "root と状態表示の変数を保持し、2つの予約ID集合を空にする",
    #   "引数": {
    #     "root": "親のTkウィンドウ",
    #     "status": "状態表示の変数"
    #   },
    #   "戻り値": []
    # }
    def __init__(self, root: tk.Tk, status: tk.StringVar) -> None:
        self.root = root
        self.status = status
        self._launch_poll_ids: set[str] = set()
        # プレイテストの状態表示の定期確認。起動待ちの監視とは分けて管理する
        self._state_poll_ids: set[str] = set()

    # {
    #   "責務": "起動の終了監視に使う予約を1つ作る（予約は起動監視の集合で管理する）",
    #   "処理": "root.after で callback を予約し、実行時に予約IDを集合から外してから callback を呼ぶ",
    #   "引数": {
    #     "ms": "待つ時間（ミリ秒）",
    #     "callback": "時間が経った時に呼ぶ関数"
    #   },
    #   "戻り値": [],
    #   "副作用": "root.after で予約を1つ作る"
    # }
    def after_launch(self, ms: int, callback: Callable[[], None]) -> None:
        self._after(self._launch_poll_ids, ms, callback)

    # {
    #   "責務": "ワーカーの完了などの状態確認に使う予約を1つ作る（予約は状態確認の集合で管理する）",
    #   "処理": "root.after で callback を予約し、実行時に予約IDを集合から外してから callback を呼ぶ",
    #   "引数": {
    #     "ms": "待つ時間（ミリ秒）",
    #     "callback": "時間が経った時に呼ぶ関数"
    #   },
    #   "戻り値": [],
    #   "副作用": "root.after で予約を1つ作る"
    # }
    def after_state(self, ms: int, callback: Callable[[], None]) -> None:
        self._after(self._state_poll_ids, ms, callback)

    # {
    #   "責務": "予約を作り、予約IDを指定の集合で管理する（共通の部品）",
    #   "処理": "ids に予約IDを入れ、実行の時にその予約IDを外してから callback を呼ぶ",
    #   "引数": {
    #     "ids": "予約IDを入れる集合",
    #     "ms": "待つ時間（ミリ秒）",
    #     "callback": "時間が経った時に呼ぶ関数"
    #   },
    #   "戻り値": [],
    #   "副作用": "root.after で予約を1つ作る"
    # }
    def _after(self, ids: set[str], ms: int, callback: Callable[[], None]) -> None:
        def run() -> None:
            ids.discard(callback_id)
            callback()

        callback_id = self.root.after(ms, run)
        ids.add(callback_id)

    # {
    #   "責務": "起動したプロセスの終了を、一定間隔で確かめる予約を作る",
    #   "処理": "LAUNCH_POLL_MS 後に poll_launch を呼ぶ予約を作る。announced は次の確認へ引き継ぐ",
    #   "引数": {
    #     "label": "画面に出す対象の名前",
    #     "launched": "起動したプロセス",
    #     "announced": "実行中の表示を出し済みかどうか"
    #   },
    #   "戻り値": [],
    #   "副作用": "root.after で起動監視の予約を1つ作る"
    # }
    def watch_launch(self, label: str, launched: LaunchedProcess, *, announced: bool) -> None:
        self.after_launch(
            LAUNCH_POLL_MS,
            lambda: self.poll_launch(label, launched, announced=announced),
        )

    # {
    #   "責務": "起動したプロセスの終了を確かめ、実行中・正常終了・異常終了の表示を出す",
    #   "処理": [
    #     "1: まだ動いていれば、初回だけ実行中の表示をして再予約する",
    #     "2: エンジンが意図的に止めた（再起動・停止）プロセスなら、異常終了の画面を出さず停止の表示にする",
    #     "3: 正常終了なら終了の表示にする",
    #     "4: 勝手に異常終了したなら、終了コードとログ末尾を画面に出す"
    #   ],
    #   "引数": {
    #     "label": "画面に出す対象の名前",
    #     "launched": "起動したプロセス",
    #     "announced": "実行中の表示を出し済みかどうか"
    #   },
    #   "戻り値": [],
    #   "副作用": "状態表示を変える。動いている間は次の確認を予約する。異常終了時はエラー画面を出す",
    #   "エラー": "ログを読めない場合はその旨を画面に出す。例外は送出しない"
    # }
    def poll_launch(self, label: str, launched: LaunchedProcess, *, announced: bool) -> None:
        exit_code = launched.poll()
        if exit_code is None:
            if not announced:
                self.status.set(f"{label}を実行中です")
            self.watch_launch(label, launched, announced=True)
            return
        # 再起動・停止でエンジンが止めたものは、異常終了として扱わない
        if launched.consume_engine_stop():
            self.status.set(f"{label}を止めました")
            return
        if exit_code == 0:
            self.status.set(f"{label}が終了しました")
            return
        self.status.set(f"{label}が異常終了しました（終了コード: {exit_code}）")
        try:
            detail = launched.log_tail().strip() or "ログ出力はありません。"
        except OSError as exc:
            detail = f"ログを読み取れませんでした: {exc}"
        messagebox.showerror(
            "実行に失敗しました",
            f"{label}が異常終了しました。\n終了コード: {exit_code}\n"
            f"ログ: {launched.log_path}\n\n{detail}",
            parent=self.root,
        )

    # {
    #   "責務": "エンジンのウィンドウが閉じられた時に、残っている監視の予約をすべて取り消す",
    #   "処理": "イベントの発生元が root の時だけ、両方の集合の予約を after_cancel して空にする。子プロセスは止めない",
    #   "引数": {
    #     "event": "Destroy のイベント"
    #   },
    #   "戻り値": [],
    #   "副作用": "予約を取り消す。起動中のゲーム・エディターは止めず、ログは起動元に残る"
    # }
    def cancel_on_destroy(self, event: tk.Event) -> None:
        if event.widget is not self.root:
            return
        for callback_id in self._launch_poll_ids:
            self.root.after_cancel(callback_id)
        self._launch_poll_ids.clear()
        for callback_id in self._state_poll_ids:
            self.root.after_cancel(callback_id)
        self._state_poll_ids.clear()
        # Preserve the previous behavior: closing the engine does not kill
        # independently running games/editors; their logs remain on disk.
