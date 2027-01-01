from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog

from . import ui_theme
from .launch_monitor import LaunchMonitor
from .manifest_loader import load_project_manifest
from .process_launcher import ProcessLauncher
from .project_creator import DEFAULT_TEMPLATE_ID, ProjectCreator, TemplateError
from .project_manifest import ProjectManifest
from .project_workspace import ProjectWorkspace
from .template_dialog import choose_template


# {
#     "責務": "エンジンの画面を切り替え、開いているプロジェクトを保持する。作業画面の部品は ProjectWorkspace が、起動の監視は LaunchMonitor が担当する",
#     "フィールド": [
#       "root: 親のTkウィンドウ",
#       "manifest: 現在開いているプロジェクトの定義",
#       "launcher: プロセス起動の担当",
#       "project_creator: テンプレートからの作成担当",
#       "status: 状態表示の変数（作業画面と監視が共有する）",
#       "_monitor: 起動の終了監視と予約の取り消し（画面の切替をまたいで持ち続ける）",
#       "_workspace: 作業画面（1つだけ作り、プロジェクトを開き直す時は表示を作り直す）"
#     ]
# }
class MainWindow:
    """Switch the engine screen between projects and keep the open project."""

    # {
    #   "責務": "エンジンの画面を作り、指定の定義で作業画面を表示する",
    #   "処理": "状態表示と起動監視を作り、テーマを適用し、作業画面を作って表示する。作業画面の状態確認を1つ始める",
    #   "引数": {
    #     "root": "親のTkウィンドウ",
    #     "manifest": "最初に表示する定義",
    #     "launcher": "最初のプロジェクトの起動担当",
    #     "project_creator": "テンプレートからの作成担当（省略時は既定）"
    #   },
    #   "戻り値": [],
    #   "副作用": "Tkの変数と予約を作る。テーマを適用する"
    # }
    def __init__(
        self,
        root: tk.Tk,
        manifest: ProjectManifest,
        launcher: ProcessLauncher,
        project_creator: ProjectCreator | None = None,
    ) -> None:
        self.root = root
        self.manifest = manifest
        self.launcher = launcher
        self.project_creator = project_creator or ProjectCreator()
        self.status = tk.StringVar(value="準備できました")
        self._monitor = LaunchMonitor(root, self.status)
        ui_theme.apply(self.root)
        self.root.bind("<Destroy>", self._monitor.cancel_on_destroy, add="+")
        self._workspace = ProjectWorkspace(
            root,
            self.status,
            self._monitor,
            on_open=self._open_project,
            on_create=self._create_project,
        )
        self._workspace.show(manifest, launcher)
        self._workspace.start_state_poll()

    # {
    #     "責務": "指定した engine_project.json を読み込み、その定義で画面を作り直す",
    #     "処理": [
    #       "1: load_project_manifest で検証して読む",
    #       "2: 画面の選択を切り替える（古い準備や起動の結果は捨てる）",
    #       "3: 状態表示を開いたプロジェクトのフォルダーにする"
    #     ],
    #     "引数": {
    #       "manifest_path": "開く engine_project.json のパス"
    #     },
    #     "戻り値": [],
    #     "エラー": [
    #       "OSError: 読めない場合",
    #       "ValueError: 形式が不正な場合（呼び出し側で表示する）"
    #     ]
    # }
    def open_project(self, manifest_path: Path) -> None:
        manifest = load_project_manifest(manifest_path)
        self._set_project(manifest)
        self.status.set(f"プロジェクトを開きました: {manifest.root}")

    def _open_project(self) -> None:
        selected = filedialog.askopenfilename(
            title="engine_project.json を選択",
            parent=self.root,
            initialdir=str(self.manifest.root.parent),
            filetypes=(("Engine project", "engine_project.json"), ("JSON", "*.json")),
        )
        if not selected:
            return
        try:
            self.open_project(Path(selected))
        except (OSError, ValueError) as exc:
            messagebox.showerror("開けません", str(exc))
            self.status.set("プロジェクトを開けませんでした")

    # {
    #   "責務": "開くプロジェクトを切り替え、エンジンの画面を作り直す",
    #   "処理": "起動担当を作り直し、画面の子部品を消してから作業画面へ定義と起動担当を渡す。起動中の監視は残す",
    #   "引数": {"manifest": "切り替え先の定義"},
    #   "戻り値": [],
    #   "副作用": "画面の子部品を消して作り直す。古い準備の結果は作業画面が捨てる"
    # }
    def _set_project(self, manifest: ProjectManifest) -> None:
        self.manifest = manifest
        self.launcher = ProcessLauncher(manifest)
        for child in self.root.winfo_children():
            child.destroy()
        self._workspace.show(manifest, self.launcher)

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
            initialdir=str(self.manifest.root.parent),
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
            manifest = load_project_manifest(manifest_path)
            self._set_project(manifest)
        except (OSError, ValueError) as exc:
            messagebox.showerror("作成できません", str(exc))
            self.status.set("新規プロジェクトの作成に失敗しました")
            return
        self.status.set(f"新規プロジェクトを作成して開きました: {manifest_path.parent}")
        messagebox.showinfo(
            "作成しました",
            f"{manifest_path.parent}\n\nengine_project.json を作成しました。",
        )
