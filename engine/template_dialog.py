from __future__ import annotations

import tkinter as tk
from collections.abc import Sequence
from tkinter import ttk

from . import ui_theme
from .project_creator import ProjectTemplate


# {
#   責務: [
#     choose_template: テンプレートの一覧と短い説明を見せ、選んだテンプレートのIDを返す
#   ]
#   処理: [
#     1: 選択欄（名前）と説明ラベルを持つモーダルウィンドウを開く
#     2: 選択を変えると説明を更新する
#     3: 「作成」でID、「キャンセル」または閉じるで None を返す
#   ]
#   引数: [
#     parent: 親ウィンドウ
#     templates: 選べるテンプレート（1件以上）
#     default_id: 最初に選んでおくテンプレートID
#   ]
#   戻り値: [
#     template_id: 選んだテンプレートID。キャンセル時は None
#   ]
#   副作用: [
#     モーダルウィンドウを表示し、閉じるまで待つ
#   ]
# }
def choose_template(
    parent: tk.Misc, templates: Sequence[ProjectTemplate], default_id: str
) -> str | None:
    result: list[str | None] = [None]
    window = tk.Toplevel(parent)
    window.title("テンプレートを選択")
    if isinstance(parent, (tk.Tk, tk.Toplevel)):
        window.transient(parent)
    frame = ttk.Frame(window, padding=16)
    frame.pack(fill="both", expand=True)
    labels = [template.label for template in templates]
    by_label = {template.label: template for template in templates}
    default_label = next((t.label for t in templates if t.id == default_id), labels[0])
    selected = tk.StringVar(value=default_label)
    description = tk.StringVar()
    ttk.Label(frame, text="テンプレート").pack(anchor="w")
    box = ttk.Combobox(frame, textvariable=selected, values=labels, state="readonly", width=32)
    box.pack(fill="x", pady=(4, 8))
    ttk.Label(frame, textvariable=description, wraplength=320, style=ui_theme.MUTED_LABEL).pack(
        anchor="w", pady=(0, 12)
    )

    def refresh(_event: object = None) -> None:
        description.set(by_label[selected.get()].description)

    def accept() -> None:
        result[0] = by_label[selected.get()].id
        window.destroy()

    box.bind("<<ComboboxSelected>>", refresh)
    refresh()
    buttons = ttk.Frame(frame)
    buttons.pack(fill="x")
    ttk.Button(buttons, text="作成", command=accept).pack(side="right")
    ttk.Button(buttons, text="キャンセル", command=window.destroy).pack(side="right", padx=8)
    window.protocol("WM_DELETE_WINDOW", window.destroy)
    window.grab_set()
    parent.wait_window(window)
    return result[0]
