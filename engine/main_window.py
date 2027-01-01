from __future__ import annotations

import tkinter as tk
from pathlib import Path

from . import ui_theme
from .home_view import HomeView, LoadFailure
from .launch_monitor import LaunchMonitor
from .manifest_loader import load_project_manifest
from .process_launcher import ProcessLauncher
from .project_creator import ProjectCreator
from .project_manifest import ProjectManifest
from .project_workspace import ProjectWorkspace


# {
#     "責務": "エンジンの画面（ホームと作業画面）を切り替え、開いているプロジェクトと直近の読込の失敗を保持する",
#     "フィールド": [
#       "root: 親のTkウィンドウ",
#       "manifest: 現在開いているプロジェクトの定義（ホームでは None）",
#       "launcher: プロセス起動の担当（ホームでは None）",
#       "failure: 直近に読めなかった定義（無ければ None。読込に成功したら消す）",
#       "project_creator: テンプレートからの作成担当",
#       "status: 状態表示の変数（ホーム・作業画面・監視が共有する）",
#       "_monitor: 起動の終了監視と予約の取り消し（画面の切替をまたいで持ち続ける）",
#       "_workspace: 作業画面（1つだけ作り、起動・停止の完了確認を切替をまたいで持つ）",
#       "_home: ホーム画面"
#     ]
# }
class MainWindow:
    """Switch the engine screen between the home view and the open project."""

    # {
    #   "責務": "エンジンの画面を作り、定義があれば作業画面、無ければホームを表示する",
    #   "処理": "状態表示と起動監視を作り、テーマを適用し、ホームと作業画面を用意して片方を表示する",
    #   "引数": {
    #     "root": "親のTkウィンドウ",
    #     "manifest": "最初に表示する定義（省略時はホーム）",
    #     "launcher": "最初のプロジェクトの起動担当（省略時はホーム）",
    #     "project_creator": "テンプレートからの作成担当（省略時は既定）",
    #     "manifest_path": "最初の定義を読んだファイル（省略時はフォルダー内の engine_project.json）"
    #   },
    #   "戻り値": [],
    #   "副作用": "Tkの変数と予約を作る。テーマを適用する"
    # }
    def __init__(
        self,
        root: tk.Tk,
        manifest: ProjectManifest | None = None,
        launcher: ProcessLauncher | None = None,
        project_creator: ProjectCreator | None = None,
        *,
        manifest_path: Path | None = None,
    ) -> None:
        self.root = root
        self.manifest = manifest
        self.launcher = launcher
        self.failure: LoadFailure | None = None
        self.project_creator = project_creator or ProjectCreator()
        self.status = tk.StringVar(value="準備できました")
        self._monitor = LaunchMonitor(root, self.status)
        ui_theme.apply(self.root)
        self.root.bind("<Destroy>", self._monitor.cancel_on_destroy, add="+")
        self._workspace = ProjectWorkspace(root, self.status, self._monitor, on_home=self.show_home)
        self._home = HomeView(
            root,
            self.status,
            self.project_creator,
            open_path=self.try_open,
            show_created=self.open_project,
        )
        if manifest is None or launcher is None:
            self.show_home()
        else:
            self._home.initial_dir = manifest.root.parent
            self._workspace.show(
                manifest, launcher, manifest_path or manifest.root / "engine_project.json"
            )

    # {
    #     "責務": "指定した定義を読み込み、その作業画面にする",
    #     "処理": [
    #       "1: load_project_manifest で検証して読む",
    #       "2: 作業画面に切り替える（準備中のGodot版は取り消す）",
    #       "3: 状態表示を開いたプロジェクトのフォルダーにする"
    #     ],
    #     "引数": {
    #       "manifest_path": "開く定義ファイルのパス"
    #     },
    #     "戻り値": [],
    #     "エラー": [
    #       "OSError: 読めない場合",
    #       "ValueError: 形式が不正な場合（呼び出し側で表示する）"
    #     ]
    # }
    def open_project(self, manifest_path: Path) -> None:
        manifest = load_project_manifest(manifest_path)
        self._set_project(manifest, manifest_path.resolve())
        self.status.set(f"プロジェクトを開きました: {manifest.root}")

    # {
    #   "責務": "定義を開き、読めなければホームにパスと理由を出す（起動時・開く・再読込の共通入口）",
    #   "処理": "open_project を呼び、OSError と ValueError は失敗として保持してホームを表示する",
    #   "引数": {"manifest_path": "開く定義ファイルのパス"},
    #   "戻り値": "開けたら True"
    # }
    def try_open(self, manifest_path: Path) -> bool:
        try:
            self.open_project(manifest_path)
        except (OSError, ValueError) as exc:
            self.failure = LoadFailure(manifest_path.resolve(), str(exc))
            self.status.set("プロジェクトを開けませんでした")
            self.show_home()
            return False
        return True

    # {
    #   "責務": "作業画面を離れてホームを表示する",
    #   "処理": "作業画面の準備と状態確認を取り消し、起動済みの監視と完了確認は残して、ホームを作り直す",
    #   "引数": [],
    #   "戻り値": [],
    #   "副作用": "画面の子部品を作り直す。起動したプロセスは止めない"
    # }
    def show_home(self) -> None:
        self._workspace.leave()
        self.manifest = None
        self.launcher = None
        self._clear()
        self._home.show(self.failure)

    # {
    #   "責務": "開くプロジェクトを切り替え、作業画面を作り直す",
    #   "処理": "保持した失敗を消し、起動担当を作り直して、画面の子部品を消してから作業画面へ渡す",
    #   "引数": {
    #     "manifest": "切り替え先の定義",
    #     "manifest_path": "定義を読んだファイル（省略時はフォルダー内の engine_project.json）"
    #   },
    #   "戻り値": [],
    #   "副作用": "画面の子部品を消して作り直す。起動中の監視は残す"
    # }
    def _set_project(self, manifest: ProjectManifest, manifest_path: Path | None = None) -> None:
        self.failure = None
        self.manifest = manifest
        self.launcher = ProcessLauncher(manifest)
        self._home.initial_dir = manifest.root.parent
        self._clear()
        self._workspace.show(
            manifest, self.launcher, manifest_path or manifest.root / "engine_project.json"
        )

    # {
    #   "責務": "ウィンドウの中身を消す",
    #   "処理": "親ウィンドウの子部品をすべて壊す",
    #   "引数": [],
    #   "戻り値": []
    # }
    def _clear(self) -> None:
        for child in self.root.winfo_children():
            child.destroy()
