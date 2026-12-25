"""エディターの「保存してテスト」ボタンが使う共通の画面処理。"""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable
from pathlib import Path
from tkinter import messagebox

from .diagnostics_dialog import show_diagnostics
from .playtest import GODOT, PlaytestResult, PlaytestService


# {
#   責務: [
#     playtest: 検証してプレイテストを起動（実行中なら再起動）し、結果を画面に出す
#   ]
#   処理: [
#     1: PlaytestService で検証→（実行中なら停止）→起動する
#     2: 状態表示に結果の1行を出す
#     3: 検証エラーなら診断のウィンドウを出し、起動失敗ならエラー画面を出す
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
    status.set(result.message)
    if result.status == "blocked":
        show_diagnostics(root, project_dir.name, list(result.diagnostics))
    elif result.status == "failed":
        messagebox.showerror("起動できません", result.message, parent=root)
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
#     stop_playtest: エンジンが起動したプレイテストを止め、結果を状態表示に出す
#   ]
#   処理: [
#     1: PlaytestService.stop で止める（起動していなければ何もしない）
#     2: 止めた・止めるものがなかった・止められなかったのいずれかを状態表示に出す
#     3: 止められなかったときはエラー画面を出す
#   ]
#   引数: [
#     root: 親ウィンドウ
#     project_dir: 対象プロジェクトのフォルダー（engine_project.json がある場所）
#     status: 状態表示の変数
#   ]
#   戻り値: [
#     stopped: 止めたならTrue（bool）
#   ]
#   副作用: [
#     エンジンが起動したゲームの子プロセスを止める。他のプロセスには触れない
#   ]
# }
def stop_playtest(root: tk.Misc, project_dir: Path, status: tk.StringVar) -> bool:
    try:
        stopped = PlaytestService(project_dir / "engine_project.json").stop()
    except OSError as error:
        status.set("プレイテストを止められませんでした")
        messagebox.showerror("止められません", str(error), parent=root)
        return False
    status.set("プレイテストを停止しました" if stopped else "起動中のプレイテストはありません")
    return stopped
