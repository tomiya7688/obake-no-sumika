from __future__ import annotations

import tkinter as tk
from collections.abc import Sequence
from tkinter import ttk

from . import ui_theme
from .project_diagnostics import ERROR, WARNING, Diagnostic, summarize

SEVERITY_LABELS = {ERROR: "エラー", WARNING: "警告", "info": "情報"}


# {
#   責務: [
#     summary_text: 診断の件数を、利用者に見せる1行にする
#   ]
#   引数: [
#     diagnostics: 診断の一覧
#   ]
#   戻り値: [
#     text: 問題がなければ「問題は見つかりませんでした」、あれば件数
#   ]
# }
def summary_text(diagnostics: Sequence[Diagnostic]) -> str:
    if not diagnostics:
        return "問題は見つかりませんでした"
    counts = summarize(list(diagnostics))
    return f"エラー {counts['error']} 件 / 警告 {counts['warning']} 件 / 情報 {counts['info']} 件"


# {
#   責務: [
#     show_diagnostics: 診断を重大度・内容・ファイルの一覧で見せるウィンドウを開く
#   ]
#   処理: [
#     1: 件数の要約と、診断の一覧（重大度・コード・説明・ファイル）を表示する
#     2: 問題がなければ、問題がないことを明示する
#     3: 閉じるまで待つ
#   ]
#   引数: [
#     parent: 親ウィンドウ
#     title: ウィンドウの題名（プロジェクト名など）
#     diagnostics: 診断の一覧
#   ]
#   戻り値: []
#   副作用: [
#     モーダルウィンドウを表示する。ファイルは書き換えない
#   ]
# }
def show_diagnostics(parent: tk.Misc, title: str, diagnostics: Sequence[Diagnostic]) -> None:
    window = tk.Toplevel(parent)
    window.title(f"プロジェクトの診断 - {title}")
    if isinstance(parent, (tk.Tk, tk.Toplevel)):
        window.transient(parent)
    window.minsize(640, 280)
    frame = ttk.Frame(window, padding=16)
    frame.pack(fill="both", expand=True)
    ttk.Label(frame, text=summary_text(diagnostics), style=ui_theme.TITLE_LABEL).pack(
        anchor="w", pady=(0, 8)
    )
    if diagnostics:
        columns = ("severity", "code", "message", "file")
        table = ttk.Treeview(frame, columns=columns, show="headings", height=10)
        for name, label, width in (
            ("severity", "重大度", 70),
            ("code", "種類", 160),
            ("message", "内容", 320),
            ("file", "ファイル", 140),
        ):
            table.heading(name, text=label)
            table.column(name, width=width, anchor="w")
        for item in diagnostics:
            table.insert(
                "",
                "end",
                values=(
                    SEVERITY_LABELS.get(item.severity, item.severity),
                    item.code,
                    item.message,
                    item.file,
                ),
            )
        table.pack(fill="both", expand=True)
        ttk.Label(
            frame,
            text="エラーは、ゲームを起動できない問題です。警告は、読み込み時に捨てられる項目などです。",
            style=ui_theme.MUTED_LABEL,
            wraplength=600,
        ).pack(anchor="w", pady=(8, 0))
    ttk.Button(frame, text="閉じる", command=window.destroy).pack(anchor="e", pady=(12, 0))
    window.protocol("WM_DELETE_WINDOW", window.destroy)
    window.grab_set()
    parent.wait_window(window)
