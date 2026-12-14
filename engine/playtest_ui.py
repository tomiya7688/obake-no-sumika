"""エディターの「保存してテスト」ボタンが使う共通の画面処理。"""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import messagebox

from .diagnostics_dialog import show_diagnostics
from .playtest import GODOT, PlaytestResult, PlaytestService


# {
#   責務: [
#     save_and_playtest: 保存に成功したときだけ、検証してプレイテストを起動し、結果を画面に出す
#   ]
#   処理: [
#     1: save() を呼び、Falseなら何もしない（保存失敗・取消ではゲームを起動しない）
#     2: PlaytestService で検証→起動する
#     3: 検証エラーなら診断のウィンドウを出し、起動失敗ならエラー画面を出す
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
    save,
    status: tk.StringVar,
    runtime: str = GODOT,
) -> PlaytestResult | None:
    if not save():
        return None
    status.set("検証してプレイテストを起動しています")
    root.update_idletasks()
    result = PlaytestService(project_dir / "engine_project.json").start(runtime)
    status.set(result.message)
    if result.status == "blocked":
        show_diagnostics(root, project_dir.name, list(result.diagnostics))
    elif result.status == "failed":
        messagebox.showerror("起動できません", result.message, parent=root)
    return result
