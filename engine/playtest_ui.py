"""エディターの「保存してテスト」ボタンが使う共通の画面処理。"""

from __future__ import annotations

import gc
import threading
import tkinter as tk
from collections.abc import Callable
from concurrent.futures import Future
from pathlib import Path
from tkinter import messagebox

from .diagnostics_dialog import show_diagnostics
from .playtest import PlaytestResult, PlaytestService

# 起動の完了を確かめる間隔（ミリ秒）。UIスレッドを止めないための after の周期
PLAYTEST_CHECK_MS = 100
# 押した直後に状態表示へ出す文言。完了時はこの文言のままの時だけ結果で上書きする
LAUNCHING_MESSAGE = "検証してプレイテストを起動しています"


# {
#   責務: [
#     _show_result: 起動の結果を状態表示と、必要なら診断・エラー画面に出す（UIスレッドで呼ぶ）
#   ]
#   処理: [
#     1: 結果の1行を状態表示に出す
#     2: 検証エラーなら診断のウィンドウを出す
#     3: 起動失敗ならエラー画面を出す
#   ]
#   引数: [
#     root: 親ウィンドウ
#     project_dir: 対象プロジェクトのフォルダー（診断画面の見出しに使う）
#     status: 状態表示の変数
#     result: PlaytestService.start の結果
#     update_status: 状態表示を結果の1行で上書きするか（既定はTrue）
#     origin: 通知に付ける起動元の表示名（省略時は付けない）
#   ]
#   戻り値: []
#   副作用: [
#     状態表示を変える。診断・エラーの画面を出すことがある
#   ]
# }
def _show_result(
    root: tk.Misc,
    project_dir: Path,
    status: tk.StringVar,
    result: PlaytestResult,
    update_status: bool = True,
    origin: str | None = None,
) -> None:
    message = _with_origin(origin, result.message)
    if update_status:
        status.set(message)
    if result.status == "blocked":
        show_diagnostics(root, origin or project_dir.name, list(result.diagnostics))
    elif result.status == "failed":
        messagebox.showerror("起動できません", message, parent=root)


# {
#   責務: [
#     _with_origin: 通知の文の前に、起動元の表示名を付ける
#   ]
#   処理: [
#     1: 表示名が無ければ文をそのまま返し、あれば「表示名: 文」にする
#   ]
#   引数: [
#     origin: 起動元の表示名（無ければ None）
#     message: 通知の文
#   ]
#   戻り値: [
#     text: 通知する文
#   ]
# }
def _with_origin(origin: str | None, message: str) -> str:
    return message if origin is None else f"{origin}: {message}"


# {
#   責務: [
#     playtest: 検証してプレイテストを起動（実行中なら再起動）し、結果を画面に出す（同期版。エディター用）
#   ]
#   処理: [
#     1: PlaytestService で検証→（実行中なら停止）→起動する。UIスレッドで完了まで待つ
#     2: _show_result で結果を画面に出す
#   ]
#   引数: [
#     root: 親ウィンドウ
#     project_dir: 対象プロジェクトのフォルダー（engine_project.json がある場所）
#     status: 状態表示の変数
#     runtime: godot または python。None（省略）なら定義の runtimes の先頭
#   ]
#   戻り値: [
#     result: プレイテストの結果
#   ]
#   副作用: [
#     ゲームの子プロセスを起動し、実行中の前回分を止める。エディターの編集状態は変えない
#   ]
# }
def playtest(
    root: tk.Misc,
    project_dir: Path,
    status: tk.StringVar,
    runtime: str | None = None,
) -> PlaytestResult:
    status.set("検証してプレイテストを起動しています")
    root.update_idletasks()
    result = PlaytestService(project_dir / "engine_project.json").start(runtime)
    _show_result(root, project_dir, status, result)
    return result


# {
#   責務: [
#     start_playtest: エンジン画面のプレイテスト起動（検証・停止・起動）を、UIスレッドの外（ワーカー）で始める
#   ]
#   処理: [
#     1: PlaytestService を呼び出し側スレッドで作り、対象を固定する
#     2: 呼び出し側（UI）スレッドで gc.collect し、閉じた画面のTk変数やTkインタープリタをワーカー側で破棄させない
#     3: 別スレッドで start を呼ぶ。ワーカーは開始前に cancel されていないか確かめる
#     4: 結果を受け取る Future を返す（UIスレッドは完了を after のポーリングで確かめる）
#   ]
#   引数: [
#     project_dir: 対象プロジェクトのフォルダー（engine_project.json がある場所）
#     runtime: godot または python。None（省略）なら定義の runtimes の先頭
#   ]
#   戻り値: [
#     future: PlaytestResult を持つ Future（例外は結果として持つ）
#   ]
#   副作用: [
#     ワーカースレッドを1つ起動する。Tkの操作はしない
#   ]
# }
def start_playtest(project_dir: Path, runtime: str | None = None) -> Future[PlaytestResult]:
    future: Future[PlaytestResult] = Future()
    service = PlaytestService(project_dir / "engine_project.json")

    def work() -> None:
        if not future.set_running_or_notify_cancel():
            return
        try:
            future.set_result(service.start(runtime))
        except BaseException as error:
            future.set_exception(error)

    # 循環参照のTkオブジェクトがワーカー側のGCで破棄されると Tcl が異常終了するため、先に回収する
    gc.collect()
    threading.Thread(target=work, name="playtest-start", daemon=True).start()
    return future


# {
#   責務: [
#     report_start_result: 完了した起動の結果を画面に出す（UIスレッドで呼ぶ）
#   ]
#   処理: [
#     1: Future の結果を取り出す。例外（想定外の失敗を含む）はエラー画面で伝え、Noneを返す
#     2: 正常なら _show_result で結果を画面に出し、結果を返す
#   ]
#   引数: [
#     root: 親ウィンドウ
#     project_dir: 対象プロジェクトのフォルダー
#     status: 状態表示の変数
#     future: start_playtest が返した、完了済みの Future
#     update_status: 状態表示を結果で上書きするか（既定はTrue。Falseなら診断・エラーの画面だけ出す）
#     origin: 通知に付ける起動元の表示名（省略時は付けない）
#   ]
#   戻り値: [
#     result: 起動の結果。例外で失敗したときはNone
#   ]
#   副作用: [
#     状態表示を変える。失敗・診断の画面を出すことがある
#   ]
#   エラー: [
#     例外は送出しない（エラー画面で伝える）
#   ]
# }
def report_start_result(
    root: tk.Misc,
    project_dir: Path,
    status: tk.StringVar,
    future: Future[PlaytestResult],
    update_status: bool = True,
    origin: str | None = None,
) -> PlaytestResult | None:
    try:
        result = future.result()
    except Exception as error:
        if update_status:
            status.set(_with_origin(origin, "プレイテストを起動できませんでした"))
        messagebox.showerror(
            "起動できません", _with_origin(origin, f"起動できませんでした: {error}"), parent=root
        )
        return None
    _show_result(root, project_dir, status, result, update_status, origin)
    return result


# {
#   責務: [
#     PlaytestLauncher: エディターの「保存してテスト」を、検証と起動をUIスレッドの外で行い画面を止めずに進める
#   ]
#   処理: [
#     1: 保存（save）はUIスレッドで行い、失敗・取消なら起動しない
#     2: 保存に成功したら start_playtest で検証と起動をワーカーに任せ、root.after で完了を確かめる
#     3: 完了したら report_start_result で結果を画面に出す
#     4: 起動中の再押しは無視し、窓を閉じたら after を取り消して結果を捨てる
#   ]
#   フィールド: [
#     root: 親ウィンドウ（閉じた時に後片付けする）
#     project_dir: 対象プロジェクトのフォルダー（engine_project.json がある場所）
#     status: 状態表示の変数
#     runtime: godot または python。None（省略）なら定義の runtimes の先頭
#     _future: 起動中の結果（起動中でなければNone）
#     _after_id: 次の完了確認の予約ID（予約がなければNone）
#   ]
# }
class PlaytestLauncher:
    # {
    #   責務: [
    #     __init__: 保存してテストの導線を、1つのエディター画面に結びつける（UIスレッドで呼ぶ）
    #   ]
    #   処理: [
    #     1: 引数を保持する
    #     2: 窓が閉じられたら cancel する Destroy の束縛を、既存の束縛を消さずに追加する
    #   ]
    #   引数: [
    #     root: 親ウィンドウ
    #     project_dir: 対象プロジェクトのフォルダー
    #     status: 状態表示の変数
    #     runtime: godot または python。None（省略）なら定義の runtimes の先頭
    #   ]
    #   戻り値: []
    #   副作用: [
    #     root に <Destroy> の束縛を1つ追加する
    #   ]
    # }
    def __init__(
        self,
        root: tk.Misc,
        project_dir: Path,
        status: tk.StringVar,
        runtime: str | None = None,
    ) -> None:
        self.root = root
        self.project_dir = project_dir
        self.status = status
        self.runtime = runtime
        self._future: Future[PlaytestResult] | None = None
        self._after_id: str | None = None
        root.bind("<Destroy>", self._on_destroy, add="+")

    # {
    #   責務: [
    #     busy: 検証・起動が進行中かを返す（UIスレッドで呼ぶ）
    #   ]
    #   処理: [
    #     1: 結果の Future を持っているかを返す
    #   ]
    #   引数: []
    #   戻り値: [
    #     busy: 進行中ならTrue（bool）
    #   ]
    #   副作用: [
    #     なし
    #   ]
    # }
    @property
    def busy(self) -> bool:
        return self._future is not None

    # {
    #   責務: [
    #     save_and_playtest: 保存に成功したときだけ、検証してプレイテストを非同期に起動する（UIスレッドで呼ぶ）
    #   ]
    #   処理: [
    #     1: 進行中なら何もせず戻る（二重押しを無視する）
    #     2: save() を呼び、Falseなら起動しない（保存失敗・取消ではゲームを起動しない）
    #     3: start_playtest で検証と起動をワーカーに任せ、状態表示を出す
    #     4: root.after で完了の確認を予約する
    #   ]
    #   引数: [
    #     save: 保存処理。成功ならTrueを返す（UIスレッドで実行する）
    #   ]
    #   戻り値: []
    #   副作用: [
    #     保存処理を1回呼ぶ。ワーカーを1つ起動し、after を1つ予約する。エディターの編集状態は変えない
    #   ]
    # }
    def save_and_playtest(self, save: Callable[[], bool]) -> None:
        if self._future is not None:
            return
        if not save():
            return
        self._future = start_playtest(self.project_dir, self.runtime)
        self.status.set(LAUNCHING_MESSAGE)
        self._schedule()

    # {
    #   責務: [
    #     _schedule: 完了の確認を、少し後に1回予約する（UIスレッドで呼ぶ）
    #   ]
    #   処理: [
    #     1: root.after で _check を予約し、予約IDを保持する
    #   ]
    #   引数: []
    #   戻り値: []
    #   副作用: [
    #     after を1つ予約する
    #   ]
    # }
    def _schedule(self) -> None:
        self._after_id = self.root.after(PLAYTEST_CHECK_MS, self._check)

    # {
    #   責務: [
    #     _check: 起動の完了を確かめ、完了していれば結果を画面に出す（UIスレッドで呼ぶ）
    #   ]
    #   処理: [
    #     1: 予約が消費されたので予約IDを外す。結果がなければ何もしない
    #     2: 未完了なら再予約する
    #     3: 完了なら結果を外し、report_start_result で結果を出す
    #   ]
    #   引数: []
    #   戻り値: []
    #   副作用: [
    #     状態表示・診断やエラーの画面を変えることがある。完了前なら after を予約する
    #   ]
    # }
    def _check(self) -> None:
        self._after_id = None
        future = self._future
        if future is None:
            return
        if not future.done():
            self._schedule()
            return
        self._future = None
        # 起動中の表示から変わっていれば（後から「未保存」などが出ていれば）状態表示は上書きしない
        keep_status = self.status.get() == LAUNCHING_MESSAGE
        report_start_result(
            self.root, self.project_dir, self.status, future, update_status=keep_status
        )

    # {
    #   責務: [
    #     cancel: 進行中の確認を取り消し、結果を捨てる（UIスレッドで呼ぶ）
    #   ]
    #   処理: [
    #     1: 予約があれば after_cancel で取り消す（窓が既に壊れていれば無視する）
    #     2: 結果の Future を外し、進行中でない状態に戻す
    #   ]
    #   引数: []
    #   戻り値: []
    #   副作用: [
    #     after を取り消す。ワーカーで進むプレイテストの起動は止めない（すでに起動したゲームは止めない）
    #   ]
    #   エラー: [
    #     窓が既に壊れていた場合の tk.TclError は握りつぶす
    #   ]
    # }
    def cancel(self) -> None:
        if self._after_id is not None:
            try:
                self.root.after_cancel(self._after_id)
            except tk.TclError:
                pass
            self._after_id = None
        self._future = None

    # {
    #   責務: [
    #     _on_destroy: 窓が閉じられたときに、自分の窓の破棄だけで cancel を呼ぶ（UIスレッドで呼ぶ）
    #   ]
    #   処理: [
    #     1: 破棄されたウィジェットが自分の root のときだけ cancel する（子ウィジェットの破棄では何もしない）
    #   ]
    #   引数: [
    #     event: Destroy イベント
    #   ]
    #   戻り値: []
    #   副作用: [
    #     cancel と同じ（after の取り消し、結果の破棄）
    #   ]
    # }
    def _on_destroy(self, event: tk.Event) -> None:
        if str(event.widget) == str(self.root):
            self.cancel()


# {
#   責務: [
#     playtest_running: エンジンが起動したプレイテストが今動いているかを返す（画面の状態表示用）
#   ]
#   処理: [
#     1: PlaytestService の記録とpidの生存を確認する。ゲームが自分で終了していれば停止中になる
#   ]
#   引数: [
#     project_dir: 対象プロジェクトのフォルダー（engine_project.json がある場所）
#   ]
#   戻り値: [
#     running: 起動中ならTrue（bool）
#   ]
#   副作用: [
#     動いていない記録は削除される。画面は変えない
#   ]
# }
def playtest_running(project_dir: Path) -> bool:
    return PlaytestService(project_dir / "engine_project.json").is_running()


# {
#   責務: [
#     start_stop_playtest: エンジンが起動したプレイテストを止める処理を、UIスレッドの外（ワーカー）で始める
#   ]
#   処理: [
#     1: PlaytestService を作る
#     2: 呼び出し側（UI）スレッドで gc.collect し、Tkオブジェクトをワーカー側で破棄させない
#     3: 別スレッドで stop を呼ぶ
#     4: 結果を受け取る Future を返す（UIスレッドは完了を after のポーリングで確かめる）
#   ]
#   引数: [
#     project_dir: 対象プロジェクトのフォルダー（engine_project.json がある場所）
#   ]
#   戻り値: [
#     future: 止めたならTrue、止めるものがなければFalseを結果に持つ Future（例外は結果として持つ）
#   ]
#   副作用: [
#     ワーカースレッドを1つ起動する。Tkの操作はしない
#   ]
# }
def start_stop_playtest(project_dir: Path) -> Future[bool]:
    future: Future[bool] = Future()
    service = PlaytestService(project_dir / "engine_project.json")

    def work() -> None:
        try:
            future.set_result(service.stop())
        except BaseException as error:
            future.set_exception(error)

    gc.collect()
    threading.Thread(target=work, name="playtest-stop", daemon=True).start()
    return future


# {
#   責務: [
#     report_stop_result: 完了した停止の結果を状態表示に出す（UIスレッドで呼ぶ）
#   ]
#   処理: [
#     1: Future の結果を取り出す。完了していることは呼び出し側が確かめている
#     2: 止めた・止めるものがなかった・止められなかったのいずれかを状態表示に出す
#     3: 止められなかったときはエラー画面を出す
#   ]
#   引数: [
#     root: 親ウィンドウ
#     status: 状態表示の変数
#     future: start_stop_playtest が返した、完了済みの Future
#     origin: 通知に付ける起動元の表示名（省略時は付けない）
#   ]
#   戻り値: []
#   副作用: [
#     状態表示を変える。失敗時はエラー画面を出す
#   ]
#   エラー: [
#     OSError 以外の例外は呼び出し側へそのまま送出する
#   ]
# }
def report_stop_result(
    root: tk.Misc, status: tk.StringVar, future: Future[bool], origin: str | None = None
) -> None:
    try:
        stopped = future.result()
    except OSError as error:
        status.set(_with_origin(origin, "プレイテストを止められませんでした"))
        messagebox.showerror("止められません", _with_origin(origin, str(error)), parent=root)
        return
    message = "プレイテストを停止しました" if stopped else "起動中のプレイテストはありません"
    status.set(_with_origin(origin, message))
