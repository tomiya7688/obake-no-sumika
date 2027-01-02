from __future__ import annotations

import os
import tkinter as tk
from collections.abc import Callable
from pathlib import Path

from . import ui_theme
from .godot_runner import GodotNotFoundError, choose_godot
from .home_view import GodotChoice, HomeView, LoadFailure, RecentEntry, describe_load_error
from .launch_monitor import LaunchMonitor
from .manifest_loader import load_project_manifest
from .process_launcher import ProcessLauncher
from .project_creator import ProjectCreator
from .project_manifest import ProjectManifest
from .project_workspace import ProjectWorkspace
from .user_settings import SettingsStore, UserSettings

# 最近のプロジェクトが空の時に最初の項目として出す、同梱のプロジェクトの定義
BUNDLED_MANIFEST = Path(__file__).resolve().parents[1] / "engine_project.json"


# {
#   "責務": "定義の名前を読む。読めない・無い時は None にして、一覧には残す",
#   "処理": "load_project_manifest で読み、名前を返す。読込の失敗（OSError・ValueError）は None にする",
#   "引数": {"path": "定義ファイルの絶対パス"},
#   "戻り値": "名前（読めなければ None）"
# }
def _read_name(path: Path) -> str | None:
    """Return the project name, or None when the definition cannot be read now."""
    try:
        return load_project_manifest(path).name
    except (OSError, ValueError):
        return None


# {
#     "責務": "エンジンの画面（ホームと作業画面）を切り替え、開いているプロジェクト・直近の読込の失敗・利用者設定を保持する",
#     "フィールド": [
#       "root: 親のTkウィンドウ",
#       "manifest: 現在開いているプロジェクトの定義（ホームでは None）",
#       "launcher: プロセス起動の担当（ホームでは None）",
#       "failure: 直近に読めなかった定義（無ければ None。読込に成功したら消す）",
#       "project_creator: テンプレートからの作成担当",
#       "status: 状態表示の変数（ホーム・作業画面・監視が共有する）",
#       "settings: 利用者設定（最近のプロジェクトと Godot の場所）。保存の失敗時もここには変更を当てる",
#       "_store: 利用者設定の読み書き担当",
#       "_pending: 保存に失敗して、まだ保存できていない変更（古い順。次に保存できた時に最新の設定へ当て直す）",
#       "_pending_base: _pending を当てる前の設定の控え（保留が無い時は None。保存の失敗時だけ入れ、保存できた時に消す）",
#       "_monitor: 起動の終了監視と予約の取り消し（画面の切替をまたいで持ち続ける）",
#       "_workspace: 作業画面（1つだけ作り、起動・停止の完了確認を切替をまたいで持つ）",
#       "_home: ホーム画面"
#     ]
# }
class MainWindow:
    """Switch the engine screen between the home view and the open project."""

    # {
    #   "責務": "エンジンの画面を作り、定義があれば作業画面、無ければホームを表示する",
    #   "処理": "状態表示と起動監視を作り、利用者設定を読み（壊れていれば既定値で動き理由を出す）、テーマを適用し、ホームと作業画面を用意して片方を表示する。定義を渡された時は最近のプロジェクトへ入れる",
    #   "引数": {
    #     "root": "親のTkウィンドウ",
    #     "manifest": "最初に表示する定義（省略時はホーム）",
    #     "launcher": "最初のプロジェクトの起動担当（省略時はホーム）",
    #     "project_creator": "テンプレートからの作成担当（省略時は既定）",
    #     "manifest_path": "最初の定義を読んだファイル（省略時はフォルダー内の engine_project.json）",
    #     "settings_store": "利用者設定の読み書き担当（省略時は既定の保存先）"
    #   },
    #   "戻り値": [],
    #   "副作用": "Tkの変数と予約を作る。テーマを適用する。定義を渡された時は設定ファイルを書く"
    # }
    def __init__(
        self,
        root: tk.Tk,
        manifest: ProjectManifest | None = None,
        launcher: ProcessLauncher | None = None,
        project_creator: ProjectCreator | None = None,
        *,
        manifest_path: Path | None = None,
        settings_store: SettingsStore | None = None,
    ) -> None:
        self.root = root
        self.manifest = manifest
        self.launcher = launcher
        self.failure: LoadFailure | None = None
        self.project_creator = project_creator or ProjectCreator()
        self.status = tk.StringVar(value="準備できました")
        self._store = settings_store or SettingsStore()
        self._notices: list[str] = []
        self._pending: list[Callable[[UserSettings], UserSettings]] = []
        self._pending_base: UserSettings | None = None
        self.settings, problem = self._store.load()
        if problem is not None:
            # 状態表示は基になる文（準備できました）に残し、知らせは最後に1回だけ足す
            self._notices.append(f"設定を読めなかったため既定値で動きます: {problem}")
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
            forget_recent=self.forget_recent,
            set_godot=self.set_godot_path,
            reset_godot=self.reset_godot_path,
        )
        if manifest is None or launcher is None:
            self.show_home()
            # ホームで出す知らせは、次に開いた時の状態表示にも1回だけ足すため保留のまま残す
            if self._notices:
                self.status.set("。".join([self.status.get(), *self._notices]))
        else:
            path = (manifest_path or manifest.root / "engine_project.json").resolve()
            self._home.initial_dir = manifest.root.parent
            self._workspace.show(manifest, launcher, path)
            self.status.set(self._status(self.status.get(), self._remember(path)))

    # {
    #     "責務": "指定した定義を読み込み、その作業画面にして最近のプロジェクトへ入れる",
    #     "処理": [
    #       "1: load_project_manifest で検証して読む",
    #       "2: 作業画面に切り替える（準備中のGodot版は取り消す）",
    #       "3: 最近のプロジェクトへ入れて保存する。保存できなくても開いた状態は変えない",
    #       "4: 状態表示を開いたプロジェクトのフォルダーにする（保存の失敗があれば併せて出す）"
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
        path = manifest_path.resolve()
        self._set_project(manifest, path)
        error = self._remember(path)
        self.status.set(self._status(f"プロジェクトを開きました: {manifest.root}", error))

    # {
    #   "責務": "定義を開き、読めなければホームにパスと理由を出す（起動時・開く・再読込の共通入口）",
    #   "処理": "open_project を呼び、OSError と ValueError は日本語の理由にして失敗として保持し、ホームを表示する",
    #   "引数": {"manifest_path": "開く定義ファイルのパス"},
    #   "戻り値": "開けたら True"
    # }
    def try_open(self, manifest_path: Path) -> bool:
        try:
            self.open_project(manifest_path)
        except (OSError, ValueError) as exc:
            self.failure = LoadFailure(manifest_path.resolve(), describe_load_error(exc))
            self.status.set("プロジェクトを開けませんでした")
            self.show_home()
            return False
        return True

    # {
    #   "責務": "作業画面を離れてホームを表示する。ほかのエンジンが足した最近のプロジェクトも出す",
    #   "処理": "作業画面の準備と状態確認を取り消し、起動済みの監視と完了確認は残す。設定を読み直してから（保存できていない変更がある時は読み直さない）ホームを作り直す",
    #   "引数": [],
    #   "戻り値": [],
    #   "副作用": "画面の子部品を作り直す。起動したプロセスは止めない"
    # }
    def show_home(self) -> None:
        self._workspace.leave()
        self.manifest = None
        self.launcher = None
        self._reload_settings()
        self._render_home()

    # {
    #   "責務": "保存ファイルの最新の設定をメモリへ取り込む。保存できていない変更は守る",
    #   "処理": "保存できていない変更（_pending）がある時、またはファイルが無い・壊れている・読めない時は何もしない。読めた時だけ settings を置き換える。通知は増やさない",
    #   "引数": [],
    #   "戻り値": [],
    #   "副作用": "settings を置き換える（読むだけでファイルには書かない）"
    # }
    def _reload_settings(self) -> None:
        if self._pending:
            return
        latest = self._store.latest()
        if latest is not None:
            self.settings = latest

    # {
    #   "責務": "ホームの部品を、今の失敗・最近のプロジェクト・Godotの場所で作り直す",
    #   "処理": "画面の子部品を消し、最近のプロジェクトの一覧（空なら同梱の項目）と Godot の場所を集めてホームを出す",
    #   "引数": [],
    #   "戻り値": [],
    #   "副作用": "画面の子部品を消して作り直す"
    # }
    def _render_home(self) -> None:
        self._clear()
        self._home.show(self.failure, self._recent_entries(), self._godot_choice())

    # {
    #   "責務": "ホームに出す最近のプロジェクトの一覧を作る",
    #   "処理": "設定の一覧を順に名前付きで読む。一覧が空なら同梱のプロジェクトだけを出す",
    #   "引数": [],
    #   "戻り値": "RecentEntry の並び（新しい順）"
    # }
    def _recent_entries(self) -> tuple[RecentEntry, ...]:
        if not self.settings.recent_projects:
            return (RecentEntry(BUNDLED_MANIFEST, _read_name(BUNDLED_MANIFEST), True),)
        return tuple(
            RecentEntry(Path(item), _read_name(Path(item)), exists=Path(item).is_file())
            for item in self.settings.recent_projects
        )

    # {
    #   "責務": "ホームに出す Godot の場所と根拠を調べる",
    #   "処理": "choose_godot で利用者設定まで含めて解決する。見つからない・不正な時は理由の文を入れる。Godot は起動しない",
    #   "引数": [],
    #   "戻り値": "GodotChoice"
    # }
    def _godot_choice(self) -> GodotChoice:
        env_override = os.environ.get("GODOT_BIN") is not None
        try:
            source, path = choose_godot()
        except GodotNotFoundError as exc:
            return GodotChoice(None, "", _missing_godot_text(exc), env_override)
        except ValueError:
            # GODOT_BIN が空の時だけ ValueError になる
            return GodotChoice(
                None,
                "",
                "環境変数 GODOT_BIN が空です。設定を消すか、実行ファイルのパスを入れてください",
                env_override,
            )
        except OSError as exc:
            return GodotChoice(None, "", str(exc), env_override)
        return GodotChoice(str(path), source, None, env_override)

    # {
    #   "責務": "最近のプロジェクトへ定義を入れて、設定を保存する",
    #   "処理": "自分の変更を最新の設定へ当てて保存する（_update）。保存の失敗は理由の文にして返す（画面の操作は続ける）",
    #   "引数": {"manifest_path": "開けた定義ファイルの絶対パス"},
    #   "戻り値": "保存できなければ理由の文。成功なら None"
    # }
    def _remember(self, manifest_path: Path) -> str | None:
        return self._update(lambda settings: settings.remember_project(manifest_path))

    # {
    #   "責務": "最近のプロジェクトの一覧から1件を外す",
    #   "処理": "外す変更を最新の設定へ当てて保存し、ホームを出し直す。定義のファイルには触れない",
    #   "引数": {"path_text": "外す定義ファイルのパスの文字列"},
    #   "戻り値": [],
    #   "副作用": "設定ファイルを書く。画面を作り直す"
    # }
    def forget_recent(self, path_text: str) -> None:
        error = self._update(lambda settings: settings.forget_project(path_text))
        self.status.set(self._status("一覧から外しました", error))
        self._render_home()

    # {
    #   "責務": "利用者が選んだ Godot の実行ファイルを、使う場所として保存する",
    #   "処理": "ファイルが無ければ保存せず状態表示に出す。あれば絶対パスを設定として最新の設定へ当てて保存し、ホームを出し直す",
    #   "引数": {"path": "選ばれた実行ファイル"},
    #   "戻り値": [],
    #   "副作用": "設定ファイルを書く。画面を作り直す"
    # }
    def set_godot_path(self, path: Path) -> None:
        if not path.is_file():
            self.status.set(
                f"Godot の場所を変えられませんでした: ファイルが見つかりません（{path}）"
            )
            return
        godot = str(path.resolve())
        error = self._update(lambda settings: settings.with_godot_path(godot))
        message = "Godot の場所を変えました"
        self.status.set(self._status(message, error))
        self._render_home()

    # {
    #   "責務": "Godot の場所の指定を消し、自動検出へ戻す",
    #   "処理": "godot_path を未指定にする変更を最新の設定へ当てて保存し、ホームを出し直す",
    #   "引数": [],
    #   "戻り値": [],
    #   "副作用": "設定ファイルを書く。画面を作り直す"
    # }
    def reset_godot_path(self) -> None:
        error = self._update(lambda settings: settings.with_godot_path(None))
        message = "Godot を自動検出に戻しました"
        self.status.set(self._status(message, error))
        self._render_home()

    # {
    #   "責務": "自分の変更を、ほかのエンジンの変更を消さずに利用者設定へ保存する",
    #   "処理": [
    #     "1: 保存できていない変更（_pending）と今回の変更を、古い順に最新の設定へ当てて保存する（SettingsStore.update）",
    #     "2: 成功したら、保存した設定を settings にし、保留を空にする。退避があれば知らせを残す",
    #     "3: 失敗（OSError）したら、今回の変更を保留に残し、settings には今回の変更だけを当てる（保留の分は既にメモリにある）。保留が空だった時だけ、今回の変更を当てる前の設定を _pending_base に控える",
    #     "4: 次の保存では、保留がある時は _pending_base へ保留と今回の変更を当てる（settings を元にすると保留を二重に当ててしまうため）。保留が無い時は settings へ当てる",
    #     "5: 成功したら保留と _pending_base を空にする"
    #   ],
    #   "引数": {"change": "最新の設定に当てる変更（純粋な関数）"},
    #   "戻り値": "保存できなければ理由の文。成功なら None",
    #   "副作用": "設定ファイルを書く。settings・保留・_pending_base を更新する"
    # }
    def _update(self, change: Callable[[UserSettings], UserSettings]) -> str | None:
        changes = [*self._pending, change]
        # 保留がある時は、保留を当てる前の控えを元にして二重に当てないようにする
        fallback = self._pending_base if self._pending_base is not None else self.settings

        def apply_all(base: UserSettings) -> UserSettings:
            for item in changes:
                base = item(base)
            return base

        try:
            settings, moved = self._store.update(apply_all, fallback)
        except OSError as exc:
            if not self._pending:
                self._pending_base = self.settings
            self._pending = changes
            self.settings = change(self.settings)
            return f"設定を保存できませんでした（{exc}）。エンジンの操作は続けられます"
        self._pending = []
        self._pending_base = None
        self.settings = settings
        if moved is not None:
            self._notices.append(f"壊れた設定を {moved.name} に退避しました")
        return None

    # {
    #   "責務": "状態表示の文を作り、まだ出していない通知（設定の読込の失敗・退避の知らせ）を1回だけ添える",
    #   "処理": "メッセージと保存の失敗の文を「。」でつなぎ、保留中の通知を加えて、保留を空にする",
    #   "引数": {
    #     "message": "この操作の結果の文",
    #     "error": "設定の保存の失敗の文（無ければ None）"
    #   },
    #   "戻り値": "状態表示に出す文"
    # }
    def _status(self, message: str, error: str | None = None) -> str:
        """Join the result with any notice that has not been shown yet."""
        parts = [message]
        if error is not None:
            parts.append(error)
        parts.extend(self._notices)
        self._notices.clear()
        return "。".join(parts)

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


# {
#   "責務": "見つからなかった Godot の理由を、ホームに出す日本語の文にする",
#   "処理": "例外の種類（kind）で分け、自動検出は「変更」での指定を、GODOT_BIN は指すファイルが無いことを示す。他の種類は例外の文を使う",
#   "引数": {"exc": "choose_godot が投げた GodotNotFoundError"},
#   "戻り値": "表示する日本語の文"
# }
def _missing_godot_text(exc: GodotNotFoundError) -> str:
    """Explain the missing Godot by its kind, never by matching the message text."""
    if exc.kind == "auto":
        return "見つかりません。「変更」から Godot 4 の実行ファイルを選んでください"
    if exc.kind == "env":
        return f"環境変数 GODOT_BIN が指すファイルがありません: {exc.path}"
    if exc.kind == "settings":
        return f"利用者設定の Godot が見つかりません: {exc.path}（「自動検出に戻す」で直せます）"
    return str(exc)
