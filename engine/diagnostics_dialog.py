from __future__ import annotations

import tkinter as tk
from collections.abc import Callable, Sequence
from tkinter import ttk

from . import ui_theme
from .diagnostic_editor import editor_id_for_diagnostic
from .project_diagnostics import ERROR, WARNING, Diagnostic, summarize
from .project_manifest import ProjectManifest

SEVERITY_LABELS = {ERROR: "エラー", WARNING: "警告", "info": "情報"}
OPEN_EDITOR_LABEL = "対応するエディターを開く"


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
#     show_diagnostics: 診断を重大度・内容・ファイルの一覧で見せ、選んだ行の対応エディターを開けるウィンドウを開く
#   ]
#   処理: [
#     1: 件数の要約と、診断の一覧（重大度・コード・説明・ファイル）を表示する
#     2: 問題がなければ、問題がないことを明示する
#     3: manifest があれば各行の対応エディターを調べ、選んだ行に対応がある時だけ「対応するエディターを開く」を押せるようにする
#     4: 閉じるまで待つ
#   ]
#   引数: [
#     parent: 親ウィンドウ
#     title: ウィンドウの題名（プロジェクト名など）
#     diagnostics: 診断の一覧
#     manifest: 診断の対応先を調べるためのプロジェクト定義。省略時は対応なし
#     open_editor: エディターIDを受け取って起動する関数（統合画面の既存の起動を渡す）。省略時は押せない
#     launchable_ids: 起動できるエディターIDの集合。対応がこの集合に無い行は押せない。省略時は制限なし
#   ]
#   戻り値: []
#   副作用: [
#     モーダルウィンドウを表示する。ファイルは書き換えない。ボタンを押すとエディターを起動する
#   ]
# }
def show_diagnostics(
    parent: tk.Misc,
    title: str,
    diagnostics: Sequence[Diagnostic],
    manifest: ProjectManifest | None = None,
    open_editor: Callable[[str], None] | None = None,
    launchable_ids: frozenset[str] | None = None,
) -> None:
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
        # 行のID（iid）ごとに、その診断を直せるエディターのID（無ければ None）を覚えておく
        editor_by_row: dict[str, str | None] = {}
        for item in diagnostics:
            row = table.insert(
                "",
                "end",
                values=(
                    SEVERITY_LABELS.get(item.severity, item.severity),
                    item.code,
                    item.message,
                    item.file,
                ),
            )
            editor_id = editor_id_for_diagnostic(manifest, item) if manifest is not None else None
            # 起動できないIDは対応なしとして扱い、ボタンを押せないようにする
            if (
                editor_id is not None
                and launchable_ids is not None
                and editor_id not in launchable_ids
            ):
                editor_id = None
            editor_by_row[row] = editor_id
        table.pack(fill="both", expand=True)
        ttk.Label(
            frame,
            text="エラーは、ゲームを起動できない問題です。警告は、読み込み時に捨てられる項目などです。",
            style=ui_theme.MUTED_LABEL,
            wraplength=600,
        ).pack(anchor="w", pady=(8, 0))

        open_button = ttk.Button(frame, text=OPEN_EDITOR_LABEL)

        def selected_editor_id() -> str | None:
            selected = table.selection()
            return editor_by_row.get(selected[0]) if selected else None

        def sync_open_button() -> None:
            # 選んだ行に対応するエディターがあり、起動の関数もある時だけ押せる
            can_open = selected_editor_id() is not None and open_editor is not None
            open_button.state(["!disabled"] if can_open else ["disabled"])

        def open_selected_editor() -> None:
            editor_id = selected_editor_id()
            if editor_id is not None and open_editor is not None:
                open_editor(editor_id)

        open_button.configure(command=open_selected_editor)
        table.bind("<<TreeviewSelect>>", lambda _event: sync_open_button())
        first_row = table.get_children()[0]
        table.selection_set(first_row)
        sync_open_button()
        open_button.pack(anchor="e", pady=(12, 0))
    ttk.Button(frame, text="閉じる", command=window.destroy).pack(anchor="e", pady=(12, 0))
    window.protocol("WM_DELETE_WINDOW", window.destroy)
    window.grab_set()
    parent.wait_window(window)
