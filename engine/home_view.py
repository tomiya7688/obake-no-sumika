"""プロジェクトを開いていない時のホーム画面（開く・新規作成・読込失敗の表示）。"""

from __future__ import annotations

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

# パスと理由と状態表示を折り返す幅（ピクセル）
WRAP_WIDTH = 420


# {
#   "責務": "直近に読めなかった定義の、指定した絶対パスとエラーの文を持つ",
#   "フィールド": ["path: 指定した定義ファイルの絶対パス", "message: エラーの文"]
# }
@dataclass(frozen=True)
class LoadFailure:
    """The one load failure the home screen keeps."""

    path: Path
    message: str


# {
#   "責務": "ホーム画面を描き、開く・新規作成・読込失敗後の診断と再読込を担当する。プロジェクト固有の操作は出さない",
#   "フィールド": [
#     "root: 親のTkウィンドウ",
#     "status: 状態表示の変数（作業画面と共有する）",
#     "project_creator: テンプレートからの作成担当",
#     "initial_dir: ファイル選択を最初に開くフォルダー（開くたびに呼び出し側が更新する）",
#     "_open_path: 定義ファイルを開く操作（失敗の表示も受け持つ）",
#     "_show_created: 作成した定義を読んで作業画面にする操作（失敗は例外で返す）"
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
    #     "show_created": "作成した定義ファイルを作業画面で開く操作"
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
    ) -> None:
        self.root = root
        self.status = status
        self.project_creator = project_creator
        self.initial_dir = Path.cwd()
        self._open_path = open_path
        self._show_created = show_created

    # {
    #   "責務": "ホームの部品を組み立てる。読込の失敗があればパス・理由・診断と再読込のボタンを出す",
    #   "処理": "題名と最小サイズを設定し、新規作成・開く・失敗の表示・状態表示を置く",
    #   "引数": {"failure": "直近の読込の失敗（無ければ None）"},
    #   "戻り値": [],
    #   "副作用": "親ウィンドウに部品を追加する。前の画面の部品は呼び出し側が消しておく"
    # }
    def show(self, failure: LoadFailure | None) -> None:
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
        if failure is not None:
            ttk.Separator(frame).pack(fill="x", pady=8)
            ttk.Label(frame, text="プロジェクトの定義を読み込めませんでした").pack(
                anchor="w", pady=(0, 4)
            )
            for text in (str(failure.path), failure.message):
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
