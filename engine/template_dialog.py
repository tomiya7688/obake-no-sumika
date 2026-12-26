from __future__ import annotations

import tkinter as tk
from collections.abc import Callable, Sequence
from pathlib import Path
from tkinter import ttk

from . import ui_theme
from .project_creator import ProjectCreator, ProjectTemplate


# {
#   責務: [
#     choose_template: テンプレートを選ばせ、作成直前に作成先・プロジェクト名・テンプレート名を確認させて、選んだテンプレートのIDを返す
#   ]
#   処理: [
#     1: 選択欄（名前）と説明ラベルを持つモーダルウィンドウを開く（選択画面）
#     2: 選択を変えると説明を更新する
#     3: 選択画面の「作成」で確認画面へ進む。確認画面は作成先の完全なパス・プロジェクト名・テンプレート名を表示する
#     4: 確認画面の「作成」でID、「戻る」で選択画面へ戻る（選んでいたテンプレートは保持する）
#     5: 選択画面の「キャンセル」または閉じるで None を返す
#   ]
#   引数: [
#     parent: 親ウィンドウ
#     templates: 選べるテンプレート（1件以上）
#     default_id: 最初に選んでおくテンプレートID
#     project_name: 作成するプロジェクト名（確認画面に表示する。未指定は空文字）
#     destination: 作成先の親フォルダー（確認画面で 親フォルダー/プロジェクト名 の完全なパスとして表示する。未指定は None）
#   ]
#   戻り値: [
#     template_id: 確認画面で「作成」を押した時のテンプレートID。キャンセル時は None
#   ]
#   副作用: [
#     モーダルウィンドウを表示し、閉じるまで待つ。ウィンドウの中身は画面ごとに作り直す
#   ]
# }
def choose_template(
    parent: tk.Misc,
    templates: Sequence[ProjectTemplate],
    default_id: str,
    *,
    project_name: str = "",
    destination: Path | None = None,
) -> str | None:
    result: list[str | None] = [None]
    window = tk.Toplevel(parent)
    window.title("テンプレートを選択")
    if isinstance(parent, (tk.Tk, tk.Toplevel)):
        window.transient(parent)
    labels = [template.label for template in templates]
    by_label = {template.label: template for template in templates}
    default_label = next((t.label for t in templates if t.id == default_id), labels[0])
    # 選択画面と確認画面で共有する選択状態（戻っても選んだテンプレートを保つ）
    selected = tk.StringVar(value=default_label)
    description = tk.StringVar()
    # 現在表示している画面のフレーム（画面切り替え時に作り直す）
    current: list[ttk.Frame] = []

    def show(build: Callable[[ttk.Frame], None]) -> None:
        # 既存の画面を消してから新しい画面を組み立てる
        for old in current:
            old.destroy()
        current.clear()
        frame = ttk.Frame(window, padding=16)
        frame.pack(fill="both", expand=True)
        current.append(frame)
        build(frame)

    def build_select(frame: ttk.Frame) -> None:
        # 選択画面: テンプレート選択と説明、「作成」「キャンセル」
        ttk.Label(frame, text="テンプレート").pack(anchor="w")
        box = ttk.Combobox(frame, textvariable=selected, values=labels, state="readonly", width=32)
        box.pack(fill="x", pady=(4, 8))
        ttk.Label(frame, textvariable=description, wraplength=320, style=ui_theme.MUTED_LABEL).pack(
            anchor="w", pady=(0, 12)
        )

        def refresh(_event: object = None) -> None:
            description.set(by_label[selected.get()].description)

        box.bind("<<ComboboxSelected>>", refresh)
        refresh()
        buttons = ttk.Frame(frame)
        buttons.pack(fill="x")
        ttk.Button(buttons, text="作成", command=lambda: show(build_confirm)).pack(side="right")
        ttk.Button(buttons, text="キャンセル", command=window.destroy).pack(side="right", padx=8)

    def build_confirm(frame: ttk.Frame) -> None:
        # 確認画面: 作成先・プロジェクト名・テンプレート名を見せ、「作成」「戻る」
        template = by_label[selected.get()]
        rows = (
            ("作成先（完全なパス）", describe_destination(project_name, destination)),
            ("プロジェクト名", project_name.strip() or "（未指定）"),
            ("テンプレート", template.label),
        )
        for title, value in rows:
            ttk.Label(frame, text=title).pack(anchor="w")
            ttk.Label(frame, text=value, wraplength=360, style=ui_theme.MUTED_LABEL).pack(
                anchor="w", pady=(0, 8)
            )

        def accept() -> None:
            result[0] = template.id
            window.destroy()

        buttons = ttk.Frame(frame)
        buttons.pack(fill="x", pady=(8, 0))
        ttk.Button(buttons, text="作成", command=accept).pack(side="right")
        ttk.Button(buttons, text="戻る", command=lambda: show(build_select)).pack(
            side="right", padx=8
        )

    show(build_select)
    window.protocol("WM_DELETE_WINDOW", window.destroy)
    window.grab_set()
    parent.wait_window(window)
    return result[0]


# {
#   責務: [
#     describe_destination: 作成されるプロジェクトフォルダーの完全なパスを確認画面用の文字に直す
#   ]
#   処理: [
#     1: 作成先またはプロジェクト名が未指定なら「（未指定）」を返す
#     2: ProjectCreator と同じ規則でプロジェクト名を整え、作成先の絶対パスと連結する
#     3: 名前が整えられない（空になる）場合は「プロジェクト名が不正です」を返す
#   ]
#   引数: [
#     project_name: プロジェクト名
#     destination: 作成先の親フォルダー（None は未指定）
#   ]
#   戻り値: [
#     text: 確認画面に表示する文字
#   ]
#   エラー: [
#     なし（不正な名前は文字で伝え、例外にしない）
#   ]
# }
def describe_destination(project_name: str, destination: Path | None) -> str:
    if destination is None or not project_name.strip():
        return "（未指定）"
    try:
        # 作成時と同じ名前規則を使い、表示するパスと実際に作るパスを一致させる
        cleaned = ProjectCreator()._clean_name(project_name)
    except ValueError:
        return "プロジェクト名が不正です"
    return str(destination.resolve() / cleaned)
