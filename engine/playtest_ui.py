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
from .playtest import GODOT, PlaytestResult, PlaytestService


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
) -> None:
    status.set(result.message)
    if result.status == "blocked":
        show_diagnostics(root, project_dir.name, list(result.diagnostics))
    elif result.status == "failed":
        messagebox.showerror("起動できません", result.message, parent=root)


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
#     runtime: godot または python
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
    runtime: str = GODOT,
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
#     runtime: godot または python
#   ]
#   戻り値: [
#     future: PlaytestResult を持つ Future（例外は結果として持つ）
#   ]
#   副作用: [
#     ワーカースレッドを1つ起動する。Tkの操作はしない
#   ]
# }
def start_playtest(project_dir: Path, runtime: str = GODOT) -> Future[PlaytestResult]:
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
) -> PlaytestResult | None:
    try:
        result = future.result()
    except Exception as error:
        status.set("プレイテストを起動できませんでした")
        messagebox.showerror("起動できません", f"起動できませんでした: {error}", parent=root)
        return None
    _show_result(root, project_dir, status, result)
    return result


# {
#   責務: [
#     save_and_playtest: 保存に成功したときだけ、検証してプレイテストを起動し、結果を画面に出す
#   ]
#   処理: [
#     1: save() を呼び、Falseなら何もしない（保存失敗・取消ではゲームを起動しない）
#     2: playtest() で検証→起動する
#   ]
#   引数: [
#     root: 親ウィンドウ
#     project_dir: 対象プロジェクトのフォルダー（engine_project.json がある場所）
#     save: 保存処理。成功ならTrueを返す
#     status: 状態表示の変数
#     runtime: godot または python
#   ]
#   戻り値: [
#     result: プレイテストの結果。保存に失敗して起動しなかったときはNone
#   ]
#   副作用: [
#     ゲームの子プロセスを起動する。エディターの編集状態は変えない
#   ]
# }
def save_and_playtest(
    root: tk.Misc,
    project_dir: Path,
    save: Callable[[], bool],
    status: tk.StringVar,
    runtime: str = GODOT,
) -> PlaytestResult | None:
    if not save():
        return None
    return playtest(root, project_dir, status, runtime)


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
#   ]
#   戻り値: []
#   副作用: [
#     状態表示を変える。失敗時はエラー画面を出す
#   ]
#   エラー: [
#     OSError 以外の例外は呼び出し側へそのまま送出する
#   ]
# }
def report_stop_result(root: tk.Misc, status: tk.StringVar, future: Future[bool]) -> None:
    try:
        stopped = future.result()
    except OSError as error:
        status.set("プレイテストを止められませんでした")
        messagebox.showerror("止められません", str(error), parent=root)
        return
    status.set("プレイテストを停止しました" if stopped else "起動中のプレイテストはありません")
