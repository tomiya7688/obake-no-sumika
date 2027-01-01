"""プロジェクトを開いていない時のホーム画面（開く・新規作成・最近のプロジェクト・Godotの場所・読込失敗の表示）。"""

from __future__ import annotations

import functools
import json
import tkinter as tk
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

from . import ui_theme
from .diagnostics_dialog import show_diagnostics, summary_text
from .project_creator import DEFAULT_TEMPLATE_ID, ProjectCreator, TemplateError
from .project_diagnostics import diagnose_project
from .scroll_frame import ScrollFrame, fit_to_body
from .template_dialog import choose_template
from .user_settings import describe_json_error

# パスと理由と状態表示を折り返す幅（ピクセル）
WRAP_WIDTH = 420


# {
#   "責務": "直近に読めなかった定義の、指定した絶対パスとエラーの文を持つ",
#   "フィールド": ["path: 指定した定義ファイルの絶対パス", "message: エラーの文（日本語）"]
# }
@dataclass(frozen=True)
class LoadFailure:
    """The one load failure the home screen keeps."""

    path: Path
    message: str


# {
#   "責務": "最近のプロジェクトの1行を表す",
#   "フィールド": [
#     "path: 定義ファイルの絶対パス",
#     "name: 定義から読んだ名前（読めない時は None）",
#     "is_bundled: 一覧が空の時に出す同梱のプロジェクトかどうか（外すボタンを出さない）",
#     "exists: 定義ファイルが今あるかどうか（無ければ「見つかりません」、あって読めなければ開いて診断できる）"
#   ]
# }
@dataclass(frozen=True)
class RecentEntry:
    """One row of the recent list; a missing definition stays listed so the user can remove it."""

    path: Path
    name: str | None
    is_bundled: bool = False
    exists: bool = True


# {
#   "責務": "ホームに出す Godot の場所と、その根拠を持つ",
#   "フィールド": [
#     "path: 使われる実行ファイルのパス（見つからない時は None）",
#     "source: 選んだ根拠（引数・環境変数 GODOT_BIN・利用者設定・自動検出）。見つからない時は空",
#     "reason: 見つからない時の理由の文",
#     "env_override: GODOT_BIN が設定されていて、それが優先されるかどうか"
#   ]
# }
@dataclass(frozen=True)
class GodotChoice:
    """What the home screen shows about the Godot in use."""

    path: str | None
    source: str
    reason: str | None
    env_override: bool


# {
#   "責務": "読込の例外を、利用者に分かる日本語の文にする",
#   "処理": [
#     "1: JSON の解析失敗なら、行と列を付けた文にする",
#     "2: 内側に JSON の解析失敗があれば（ファイル名の前置きを残して）その部分だけ置き換える",
#     "3: それ以外は例外の文をそのまま使う"
#   ],
#   "引数": {"exc": "読込で起きた OSError または ValueError"},
#   "戻り値": "表示する文字列"
# }
def describe_load_error(exc: Exception) -> str:
    """Translate the JSON part of a load error; other texts stay as they are."""
    if isinstance(exc, json.JSONDecodeError):
        return describe_json_error(exc)
    cause = exc.__cause__
    if isinstance(cause, json.JSONDecodeError):
        text = str(exc)
        inner = str(cause)
        if text.endswith(inner):
            return text[: -len(inner)] + describe_json_error(cause)
    return str(exc)


# {
#   "責務": "ホーム画面を描き、開く・新規作成・最近のプロジェクト・Godotの場所・読込失敗の表示と診断を担当する。プロジェクト固有の操作は出さない",
#   "フィールド": [
#     "root: 親のTkウィンドウ",
#     "status: 状態表示の変数（作業画面と共有する）",
#     "project_creator: テンプレートからの作成担当",
#     "initial_dir: ファイル選択を最初に開くフォルダー（開くたびに呼び出し側が更新する）",
#     "_open_path: 定義ファイルを開く操作（失敗の表示も受け持つ）",
#     "_show_created: 作成した定義を読んで作業画面にする操作（失敗は例外で返す）",
#     "_forget_recent: 最近のプロジェクトから外す操作",
#     "_set_godot: Godot の場所を指定する操作",
#     "_reset_godot: Godot の場所を自動検出へ戻す操作"
#   ]
# }
class HomeView:
    """Render and drive the screen shown while no project is open."""

    # {
    #   "責務": "ホーム画面の入れ物を作る。部品は show で作る",
    #   "処理": "引数を保持し、ファイル選択の初期フォルダーを今の作業フォルダーにする",
    #   "引数": {
    #     "root": "親のTkウィンドウ",
    #     "status": "状態表示の変数",
    #     "project_creator": "テンプレートからの作成担当",
    #     "open_path": "定義ファイルを開く操作",
    #     "show_created": "作成した定義ファイルを作業画面で開く操作",
    #     "forget_recent": "最近のプロジェクトから外す操作（パスの文字列を受け取る）",
    #     "set_godot": "Godot の場所を指定する操作（実行ファイルのパスを受け取る）",
    #     "reset_godot": "Godot の場所を自動検出へ戻す操作"
    #   },
    #   "戻り値": []
    # }
    def __init__(
        self,
        root: tk.Tk,
        status: tk.StringVar,
        project_creator: ProjectCreator,
        open_path: Callable[[Path], object],
        show_created: Callable[[Path], None],
        forget_recent: Callable[[str], None],
        set_godot: Callable[[Path], None],
        reset_godot: Callable[[], None],
    ) -> None:
        self.root = root
        self.status = status
        self.project_creator = project_creator
        self.initial_dir = Path.cwd()
        self._open_path = open_path
        self._show_created = show_created
        self._forget_recent = forget_recent
        self._set_godot = set_godot
        self._reset_godot = reset_godot

    # {
    #   "責務": "ホームの部品を組み立てる。最近のプロジェクト・Godotの場所・読込の失敗（あれば）を出す",
    #   "処理": "題名と最小サイズを設定し、新規作成・開く・最近のプロジェクト・Godotの場所・失敗の表示・状態表示を置く。全体が画面に入らない時はスクロールできる",
    #   "引数": {
    #     "failure": "直近の読込の失敗（無ければ None）",
    #     "recent": "最近のプロジェクトの一覧（新しい順）",
    #     "godot": "使われる Godot の場所と根拠"
    #   },
    #   "戻り値": [],
    #   "副作用": "親ウィンドウに部品を追加する。前の画面の部品は呼び出し側が消しておく"
    # }
    def show(
        self,
        failure: LoadFailure | None,
        recent: tuple[RecentEntry, ...],
        godot: GodotChoice,
    ) -> None:
        self.root.title("エンジン")
        self.root.minsize(460, 300)
        outer = ttk.Frame(self.root)
        outer.pack(fill="both", expand=True)
        ttk.Label(
            outer,
            textvariable=self.status,
            style=ui_theme.STATUS_LABEL,
            wraplength=WRAP_WIDTH,
            padding=(24, 0, 24, 12),
        ).pack(side="bottom", anchor="w")
        scroll = ScrollFrame(outer)
        scroll.pack(fill="both", expand=True)
        frame = ttk.Frame(scroll.body, padding=(24, 16, 24, 8))
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="ホーム", style=ui_theme.TITLE_LABEL).pack(anchor="w", pady=(0, 12))
        ttk.Button(frame, text="新規プロジェクトを作成", command=self._create_project).pack(
            fill="x", pady=3
        )
        ttk.Button(frame, text="プロジェクトを開く", command=self._choose_project).pack(
            fill="x", pady=3
        )
        self._show_recent(frame, recent)
        self._show_godot(frame, godot)
        if failure is not None:
            ttk.Separator(frame).pack(fill="x", pady=8)
            ttk.Label(frame, text="プロジェクトの定義を読み込めませんでした").pack(
                anchor="w", pady=(0, 4)
            )
            for text in (str(failure.path), f"原因: {failure.message}"):
                ttk.Label(frame, text=text, style=ui_theme.MUTED_LABEL, wraplength=WRAP_WIDTH).pack(
                    anchor="w", pady=(0, 4)
                )
            ttk.Button(frame, text="診断を開く", command=lambda: self._diagnose(failure.path)).pack(
                fill="x", pady=3
            )
            ttk.Button(
                frame, text="もう一度読み込む", command=lambda: self._open_path(failure.path)
            ).pack(fill="x", pady=3)
        # 既定の幅は作業画面と揃える
        ttk.Frame(frame, width=WRAP_WIDTH).pack()
        fit_to_body(scroll)

    # {
    #   "責務": "最近のプロジェクトの一覧を出す。名前のボタンで開き、外すボタンで一覧から消す",
    #   "処理": [
    #     "1: 見出しを置き、同梱の項目だけの時は、その理由を1行で添える",
    #     "2: 名前が読めた項目と、ファイルはあるが読めない項目はボタンにし、ファイルが無い項目だけ「見つかりません」と出す",
    #     "3: 同梱以外の項目には「一覧から外す」を置く（ファイルは消さない）"
    #   ],
    #   "引数": {
    #     "frame": "ホームの中身の枠",
    #     "recent": "最近のプロジェクトの一覧"
    #   },
    #   "戻り値": []
    # }
    def _show_recent(self, frame: ttk.Frame, recent: tuple[RecentEntry, ...]) -> None:
        ttk.Separator(frame).pack(fill="x", pady=8)
        ttk.Label(frame, text="最近のプロジェクト").pack(anchor="w", pady=(0, 4))
        if any(entry.is_bundled for entry in recent):
            ttk.Label(
                frame,
                text="最近開いた項目がないため、同梱のプロジェクトを表示しています",
                style=ui_theme.MUTED_LABEL,
                wraplength=WRAP_WIDTH,
            ).pack(anchor="w", pady=(0, 4))
        for entry in recent:
            row = ttk.Frame(frame)
            row.pack(fill="x", pady=(2, 0))
            if entry.name is not None or entry.exists:
                # ファイルはあるが読めない項目もボタンのまま残し、押すと読込失敗の表示（原因・診断・再読込）へ進む
                label = (
                    entry.name
                    if entry.name is not None
                    else f"（読み込めません）{entry.path.parent.name}"
                )
                ttk.Button(
                    row,
                    text=label,
                    command=functools.partial(self._open_path, entry.path),
                ).pack(side="left", fill="x", expand=True)
            else:
                ttk.Label(row, text="見つかりません", style=ui_theme.MUTED_LABEL).pack(
                    side="left", fill="x", expand=True
                )
            if not entry.is_bundled:
                ttk.Button(
                    row,
                    text="一覧から外す",
                    command=functools.partial(self._forget_recent, str(entry.path)),
                ).pack(side="right", padx=(6, 0))
            ttk.Label(
                frame, text=str(entry.path), style=ui_theme.MUTED_LABEL, wraplength=WRAP_WIDTH
            ).pack(anchor="w", pady=(0, 2))

    # {
    #   "責務": "使われる Godot の場所と根拠を出し、変更と自動検出への復帰の操作を置く",
    #   "処理": "見つかれば場所と根拠を、見つからなければ理由を出す。GODOT_BIN が優先される時はその旨を書く",
    #   "引数": {
    #     "frame": "ホームの中身の枠",
    #     "godot": "使われる Godot の場所と根拠"
    #   },
    #   "戻り値": []
    # }
    def _show_godot(self, frame: ttk.Frame, godot: GodotChoice) -> None:
        ttk.Separator(frame).pack(fill="x", pady=8)
        ttk.Label(frame, text="Godot の場所").pack(anchor="w", pady=(0, 4))
        if godot.path is not None:
            text = f"使用中: {godot.path}（{godot.source}）"
        else:
            # reason は利用者向けの日本語の文（見つからない理由と直し方）
            text = godot.reason or "見つかりません"
        ttk.Label(frame, text=text, style=ui_theme.MUTED_LABEL, wraplength=WRAP_WIDTH).pack(
            anchor="w", pady=(0, 4)
        )
        if godot.env_override:
            ttk.Label(
                frame,
                text="GODOT_BIN が設定されているため、ここで指定した場所は使われません。",
                style=ui_theme.MUTED_LABEL,
                wraplength=WRAP_WIDTH,
            ).pack(anchor="w", pady=(0, 4))
        row = ttk.Frame(frame)
        row.pack(fill="x", pady=3)
        ttk.Button(row, text="変更", command=self._choose_godot).pack(
            side="left", fill="x", expand=True
        )
        ttk.Button(row, text="自動検出に戻す", command=self._reset_godot).pack(
            side="left", fill="x", expand=True, padx=(6, 0)
        )

    # {
    #   "責務": "Godot の実行ファイルを選ばせて、その場所を指定する（取消なら何もしない）",
    #   "処理": "ファイル選択の結果を set_godot へ渡す",
    #   "引数": [],
    #   "戻り値": []
    # }
    def _choose_godot(self) -> None:
        selected = filedialog.askopenfilename(
            title="Godot 4 の実行ファイルを選択",
            parent=self.root,
            initialdir=str(self.initial_dir),
            filetypes=(("Godot 実行ファイル", "*.exe"), ("すべてのファイル", "*.*")),
        )
        if selected:
            self._set_godot(Path(selected))

    # {
    #   "責務": "定義ファイルを選ばせて開く（取消なら何もしない）",
    #   "処理": "ファイル選択の結果を open_path へ渡す",
    #   "引数": [],
    #   "戻り値": []
    # }
    def _choose_project(self) -> None:
        selected = filedialog.askopenfilename(
            title="engine_project.json を選択",
            parent=self.root,
            initialdir=str(self.initial_dir),
            filetypes=(("Engine project", "engine_project.json"), ("JSON", "*.json")),
        )
        if selected:
            self._open_path(Path(selected))

    # {
    #   "責務": "読めなかった定義を診断し、一覧を見せる",
    #   "処理": "diagnose_project に保持したパスを渡し、件数を状態表示に出して一覧を開く。定義が無いためエディターは開けない",
    #   "引数": {"manifest_path": "診断する定義ファイル"},
    #   "戻り値": [],
    #   "副作用": "診断のウィンドウを開く"
    # }
    def _diagnose(self, manifest_path: Path) -> None:
        diagnostics = diagnose_project(manifest_path)
        self.status.set(f"診断: {summary_text(diagnostics)}")
        show_diagnostics(self.root, manifest_path.parent.name, diagnostics)

    # {
    #   "責務": "名前・作成先・テンプレートを確認して新規プロジェクトを作り、作業画面で開く",
    #   "処理": [
    #     "1: 名前を入力させ、テンプレートの一覧を読み、作成先を選ばせる",
    #     "2: 確認画面で「作成」を押した時だけ作る",
    #     "3: 作った定義を show_created で開き、結果を知らせる"
    #   ],
    #   "引数": [],
    #   "戻り値": [],
    #   "副作用": "プロジェクトのフォルダーを作る。失敗はエラー画面と状態表示で知らせる"
    # }
    def _create_project(self) -> None:
        name = simpledialog.askstring(
            "新規プロジェクト",
            "プロジェクト名",
            parent=self.root,
        )
        if name is None:
            return
        name = name.strip()
        if not name:
            messagebox.showerror("作成できません", "プロジェクト名を入力してください。")
            return
        try:
            templates = self.project_creator.list_templates()
        except TemplateError as exc:
            messagebox.showerror("作成できません", str(exc))
            return
        parent = filedialog.askdirectory(
            title="作成先フォルダーを選択",
            parent=self.root,
            initialdir=str(self.initial_dir),
        )
        if not parent:
            return
        # 確認画面で作成先・名前・テンプレートを見せ、「作成」を押した時だけ作る（キャンセルなら何も作らない）
        template_id = choose_template(
            self.root,
            templates,
            DEFAULT_TEMPLATE_ID,
            project_name=name,
            destination=Path(parent),
        )
        if template_id is None:
            return
        try:
            manifest_path = self.project_creator.create_project(Path(parent), name, template_id)
            self._show_created(manifest_path)
        except (OSError, ValueError) as exc:
            messagebox.showerror("作成できません", str(exc))
            self.status.set("新規プロジェクトの作成に失敗しました")
            return
        self.status.set(f"新規プロジェクトを作成して開きました: {manifest_path.parent}")
        messagebox.showinfo(
            "作成しました",
            f"{manifest_path.parent}\n\nengine_project.json を作成しました。",
        )
