from __future__ import annotations

import functools
import tkinter as tk
from collections.abc import Callable
from concurrent.futures import Future
from pathlib import Path
from tkinter import messagebox, ttk

from . import playtest_ui, ui_theme
from .diagnostics_dialog import show_diagnostics, summary_text
from .godot_runner import GodotInvocation, GodotNotFoundError, describe_missing_godot
from .launch_monitor import LaunchMonitor, LaunchOrigin
from .manifest_loader import load_project_manifest
from .playtest import GODOT, PYTHON, PlaytestResult
from .process_launcher import LaunchedProcess, ProcessLauncher
from .project_diagnostics import ERROR, diagnose_project
from .project_manifest import ProjectManifest
from .scroll_frame import ScrollFrame, fit_to_body

# プレイテストの状態表示の文言と、状態を確かめる間隔（ミリ秒）
PLAYTEST_RUNNING_TEXT = "プレイテスト: 起動中"
PLAYTEST_STOPPED_TEXT = "プレイテスト: 停止中"
PLAYTEST_POLL_MS = 1000
# 停止の完了を確かめる間隔（ミリ秒）
STOP_CHECK_MS = 100
# 実行方式の選択部品に出す名前
RUNTIME_LABELS = {GODOT: "Godot版", PYTHON: "Python版"}


# {
#   "責務": "作業画面に出す起動失敗の理由の文を作る。Godot が無い時だけ日本語の案内にする",
#   "処理": [
#     "1: GodotNotFoundError なら describe_missing_godot の文を使う",
#     "2: それ以外は例外の文（str）をそのまま使う"
#   ],
#   "引数": {"exc": "起動準備・起動で投げられた例外"},
#   "戻り値": "画面に出す文"
# }
def _godot_error_text(exc: BaseException) -> str:
    """Use the Japanese guidance for a missing Godot; other errors keep their text."""
    if isinstance(exc, GodotNotFoundError):
        return describe_missing_godot(exc)
    return str(exc)


# 起動（検証・再起動・起動）の完了を確かめる間隔（ミリ秒）
START_CHECK_MS = 100
# パスと状態表示を折り返す幅（ピクセル）。長いパスで画面が横に広がらないようにする
WRAP_WIDTH = 420


# {
#   "責務": "開いているプロジェクトの作業画面（実行・エディター・プレイテスト・診断）を描き、その操作を担当する",
#   "フィールド": [
#     "root: 親のTkウィンドウ",
#     "status: 状態表示の変数（エンジンの画面と共有する）",
#     "monitor: 起動の終了監視と予約の取り消し",
#     "manifest: 表示しているプロジェクトの定義（ホームでは None）",
#     "manifest_path: 表示しているプロジェクトの定義ファイル（診断に使う）",
#     "launcher: プロセス起動の担当（ホームでは None）",
#     "_frame: 作業画面の枠（作り直すたびに置き換える）",
#     "_playtest_state: プレイテストの表示文言の変数（起動中・停止中）",
#     "_runtime: 選んでいる実行方式の変数（画面を作り直すと定義の先頭に戻る）",
#     "_runtime_buttons: 実行方式の選択部品（選択肢が1つなら空）",
#     "_godot_future: Godot起動の準備の結果（無ければ None）",
#     "_playtest_futures: プロジェクトのフォルダーごとの、プレイテスト起動の結果",
#     "_stop_futures: プロジェクトのフォルダーごとの、プレイテスト停止の結果",
#     "_run_button: 実行ボタン（Godot準備の間は押せない）",
#     "_playtest_button: プレイテストのボタン（起動中は押せない）",
#     "_stop_button: 停止のボタン（停止中は押せない）"
#   ]
# }
class ProjectWorkspace:
    """Render and drive the work screen of the open project."""

    # {
    #   "責務": "作業画面の入れ物を作り、状態の初期値を入れる。画面の部品は show で作る",
    #   "処理": "root・状態表示・監視を保持し、実行方式と状態表示の変数を作る。予約は作らない",
    #   "引数": {
    #     "root": "親のTkウィンドウ",
    #     "status": "状態表示の変数",
    #     "monitor": "起動の終了監視",
    #     "on_home": "「ホームへ戻る」ボタンの操作（エンジンの画面が受け持つ）"
    #   },
    #   "戻り値": [],
    #   "副作用": "Tkの変数を作る"
    # }
    def __init__(
        self,
        root: tk.Tk,
        status: tk.StringVar,
        monitor: LaunchMonitor,
        on_home: Callable[[], None],
    ) -> None:
        self.root = root
        self.status = status
        self._monitor = monitor
        self._on_home = on_home
        self._frame: ttk.Frame | None = None
        self.manifest: ProjectManifest | None = None
        self.manifest_path: Path | None = None
        self.launcher: ProcessLauncher | None = None
        self._run_button: ttk.Button | None = None
        # 選んでいる実行方式と、その選択部品。値は _build で定義の先頭にする
        self._runtime = tk.StringVar()
        self._runtime_buttons: dict[str, ttk.Radiobutton] = {}
        # 実行中のGodot準備。選択や画面が変わったら破棄し、起動しない
        self._godot_future: Future[GodotInvocation] | None = None
        # プレイテストの起動中・停止中の表示。画面を作り直しても同じ変数を使う
        self._playtest_state = tk.StringVar(value=PLAYTEST_STOPPED_TEXT)
        # ワーカーで進めているプレイテストの起動・停止。別のプロジェクトを開いても持ち続ける
        self._playtest_futures: dict[Path, Future[PlaytestResult]] = {}
        self._stop_futures: dict[Path, Future[bool]] = {}
        # 起動・停止のボタン（表示中のプロジェクトが起動中・停止中の間は押せない）
        self._stop_button: ttk.Button | None = None
        self._playtest_button: ttk.Button | None = None

    # {
    #   "責務": "開くプロジェクトを作業画面に表示し、画面を組み立てる",
    #   "処理": [
    #     "1: leave で前の表示の準備と状態確認を取り消す",
    #     "2: 定義・定義ファイル・起動担当を受け取り、部品を作り直す",
    #     "3: 状態表示の定期確認を1つ始める（最初の確認はすぐ行う）"
    #   ],
    #   "引数": {
    #     "manifest": "表示する定義",
    #     "launcher": "その定義で起動する担当",
    #     "manifest_path": "その定義を読んだファイル"
    #   },
    #   "戻り値": [],
    #   "副作用": "古い作業画面の部品を置き換える。起動・停止の完了確認は残す"
    # }
    def show(
        self, manifest: ProjectManifest, launcher: ProcessLauncher, manifest_path: Path
    ) -> None:
        self.leave()
        self.manifest = manifest
        self.manifest_path = manifest_path
        self.launcher = launcher
        self._playtest_state.set(PLAYTEST_STOPPED_TEXT)
        self._build()
        self._schedule_playtest_poll(0)

    # {
    #   "責務": "作業画面を離れる。準備中のGodot版と状態確認を取り消し、起動済みの監視と起動・停止の完了確認は続ける",
    #   "処理": [
    #     "1: Godot準備を取り消す（古い選択でゲームを起動しない）",
    #     "2: 状態確認の予約を取り消す",
    #     "3: 部品を壊し、定義と起動担当を外す"
    #   ],
    #   "引数": [],
    #   "戻り値": [],
    #   "副作用": "作業画面の部品を消す。予約を取り消す"
    # }
    def leave(self) -> None:
        if self._godot_future is not None:
            self._godot_future.cancel()
            self._godot_future = None
            self.status.set("Godot版の準備を取り消しました")
        self._monitor.cancel_state_checks()
        if self._frame is not None and self._frame.winfo_exists():
            self._frame.destroy()
        self._frame = None
        self._run_button = None
        self._playtest_button = None
        self._stop_button = None
        self._runtime_buttons = {}
        self.manifest = None
        self.manifest_path = None
        self.launcher = None

    # {
    #   "責務": "プロジェクト画面の部品（実行・編集・検証のボタン群）を組み立てる",
    #   "処理": "状態表示を下端に置き、残りをスクロールできる枠にする。ホームへ戻るボタン、定義の内容に応じた部品を作る。実行方式は定義の先頭を選んだ状態にし、選択肢が2つ以上の時だけ選択部品を出す。エディターが無ければその旨を出し、あれば functools.partial で editor.id を束縛する。最後に fit_to_body で中身の大きさに合わせる",
    #   "引数": [],
    #   "戻り値": [],
    #   "副作用": "新しい枠を作る（古い枠は leave が壊す）。ウィンドウの題名と最小サイズを設定する",
    #   "エラー": "なし（部品の生成で例外が出た場合はそのまま送出する）"
    # }
    def _build(self) -> None:
        manifest = self._require_manifest()
        self.root.title(f"{manifest.name} - エンジン")
        self.root.minsize(460, 300)
        # 小さい画面でも全部の操作へ届くように、足りない時だけスクロールする枠に置く
        self._frame = ttk.Frame(self.root)
        self._frame.pack(fill="both", expand=True)
        # 状態表示は文が増えても隠れないように、スクロールする範囲の外の下端に置く
        ttk.Label(
            self._frame,
            textvariable=self.status,
            style=ui_theme.STATUS_LABEL,
            wraplength=WRAP_WIDTH,
            padding=(24, 0, 24, 12),
        ).pack(side="bottom", anchor="w")
        scroll = ScrollFrame(self._frame)
        scroll.pack(fill="both", expand=True)
        frame = ttk.Frame(scroll.body, padding=(24, 16, 24, 8))
        frame.pack(fill="both", expand=True)
        ttk.Button(frame, text="ホームへ戻る", command=self._on_home).pack(anchor="w", pady=(0, 8))
        ttk.Label(
            frame, text=manifest.name, style=ui_theme.TITLE_LABEL, wraplength=WRAP_WIDTH
        ).pack(anchor="w", pady=(0, 4))
        ttk.Label(frame, text=f"type: {manifest.project_type}", style=ui_theme.MUTED_LABEL).pack(
            anchor="w", pady=(0, 4)
        )
        ttk.Label(
            frame, text=str(manifest.root), style=ui_theme.MUTED_LABEL, wraplength=WRAP_WIDTH
        ).pack(anchor="w", pady=(0, 12))
        # 選択は保存せず、画面を作るたびに定義の先頭へ戻す
        self._runtime.set(manifest.runtimes[0])
        self._runtime_buttons = {}
        if len(manifest.runtimes) > 1:
            choices = ttk.Frame(frame)
            choices.pack(fill="x", pady=(0, 4))
            ttk.Label(choices, text="実行方式").pack(side="left", padx=(0, 12))
            for runtime in manifest.runtimes:
                button = ttk.Radiobutton(
                    choices, text=RUNTIME_LABELS[runtime], value=runtime, variable=self._runtime
                )
                button.pack(side="left", padx=(0, 12))
                self._runtime_buttons[runtime] = button
        self._run_button = ttk.Button(frame, text="ゲームを実行", command=self._run_selected)
        self._run_button.pack(fill="x", pady=3)
        self._playtest_button = ttk.Button(
            frame, text="プレイテスト（再起動）", command=self._playtest
        )
        self._playtest_button.pack(fill="x", pady=3)
        self._stop_button = ttk.Button(
            frame, text="プレイテストを停止", command=self._stop_playtest
        )
        self._stop_button.pack(fill="x", pady=3)
        # このプロジェクトが起動・停止の途中なら、開き直しても押せないままにする
        self._sync_playtest_buttons()
        ttk.Label(frame, textvariable=self._playtest_state, style=ui_theme.MUTED_LABEL).pack(
            anchor="w", pady=(0, 4)
        )
        ttk.Separator(frame).pack(fill="x", pady=8)
        if not manifest.editors:
            ttk.Label(frame, text="エディターはありません", style=ui_theme.MUTED_LABEL).pack(
                anchor="w", pady=3
            )
        for editor in manifest.editors:
            ttk.Button(
                frame,
                text=editor.label,
                command=functools.partial(self._launch_editor, editor.id),
            ).pack(fill="x", pady=3)
        ttk.Separator(frame).pack(fill="x", pady=8)
        ttk.Button(frame, text="プロジェクトを検証", command=self._diagnose_project).pack(
            fill="x", pady=3
        )
        fit_to_body(scroll)

    # {
    #   "責務": "作業画面が開いている定義を返す（表示の前に呼ばれない前提の確認）",
    #   "処理": "manifest が None なら例外にし、あれば返す",
    #   "引数": [],
    #   "戻り値": [
    #     "manifest: 開いている定義"
    #   ],
    #   "エラー": "show より前に呼ばれた場合は RuntimeError"
    # }
    def _require_manifest(self) -> ProjectManifest:
        if self.manifest is None:
            raise RuntimeError("作業画面にプロジェクトが設定されていません")
        return self.manifest

    # {
    #   "責務": "開いた定義ファイルのパスを返す（表示の前に呼ばれない前提の確認）",
    #   "処理": "manifest_path が None なら例外にし、あれば返す",
    #   "引数": [],
    #   "戻り値": "定義ファイルのパス",
    #   "エラー": "show より前に呼ばれた場合は RuntimeError"
    # }
    def _require_manifest_path(self) -> Path:
        if self.manifest_path is None:
            raise RuntimeError("作業画面に定義ファイルが設定されていません")
        return self.manifest_path

    # {
    #   "責務": "今の表示から起動する対象の、起動元の値を作る（起動の時点で固定する）",
    #   "処理": "定義のフォルダーと名前に、対象の名前を組み合わせる",
    #   "引数": {"kind": "対象の名前"},
    #   "戻り値": "起動元"
    # }
    def _origin(self, kind: str) -> LaunchOrigin:
        manifest = self._require_manifest()
        return LaunchOrigin(manifest.root, manifest.name, kind)

    # {
    #     "責務": "開いているプロジェクトをまとめて診断し、結果を一覧で見せる",
    #     "処理": [
    #       "1: 診断を実行する（ファイルは書き換えない）",
    #       "2: 対応するエディターを開いた定義ファイルの今の内容で調べるため、定義を読み直す（失敗時は起動時の定義）",
    #       "3: 起動時の定義に含まれるIDだけを起動できるものとして、診断のウィンドウへ渡す",
    #       "4: 状態表示に件数を出し、診断の一覧を開く"
    #     ],
    #     "引数": [],
    #     "戻り値": [],
    #     "副作用": [
    #       "診断のウィンドウを開く"
    #     ]
    # }
    def _diagnose_project(self) -> None:
        manifest = self._require_manifest()
        diagnostics = diagnose_project(self._require_manifest_path())
        has_error = any(item.severity == ERROR for item in diagnostics)
        self.status.set(f"診断: {summary_text(diagnostics)}")
        diagnosis_manifest = self._reload_manifest_for_diagnosis()
        # ランチャーは起動時の定義でエディターを起動するため、起動できるのは起動時にもあるIDだけ
        startup_ids = {editor.id for editor in manifest.editors}
        launchable_ids = frozenset(
            editor.id for editor in diagnosis_manifest.editors if editor.id in startup_ids
        )
        show_diagnostics(
            self.root,
            manifest.name,
            diagnostics,
            manifest=diagnosis_manifest,
            open_editor=self._launch_editor,
            launchable_ids=launchable_ids,
        )
        if has_error:
            self.status.set(f"診断: {summary_text(diagnostics)}（起動前に直してください）")

    # {
    #     "責務": "診断の対応付けに使う、開いた定義ファイルの今の内容を返す",
    #     "処理": [
    #       "1: 開いた定義ファイルを読み直す",
    #       "2: 読めない・不正な場合は、画面を落とさず起動時の定義を返す"
    #     ],
    #     "引数": [],
    #     "戻り値": [
    #       "manifest: 読み直した定義、または読み直せなかった時は起動時の定義"
    #     ],
    #     "副作用": [
    #       "なし（ファイルは書き換えない）"
    #     ]
    # }
    def _reload_manifest_for_diagnosis(self) -> ProjectManifest:
        manifest = self._require_manifest()
        try:
            return load_project_manifest(self._require_manifest_path())
        except Exception:
            # 壊れた定義で画面を落とさない。対応は起動時の定義で調べる
            return manifest

    # {
    #   "責務": "選んでいる実行方式でゲームを起動する（実行ボタンの操作）",
    #   "処理": "選択が godot なら準備を始め、python ならすぐ起動する。起動できなくても別の方式へは切り替えない",
    #   "引数": [],
    #   "戻り値": []
    # }
    def _run_selected(self) -> None:
        if self._runtime.get() == GODOT:
            self._launch_godot()
        else:
            self._launch_game()

    # {
    #   "責務": "Python版のゲームを起動する（実行ボタンの既定の経路）",
    #   "処理": "_run に起動の関数を渡す",
    #   "引数": [],
    #   "戻り値": []
    # }
    def _launch_game(self) -> None:
        self._run("ゲーム", self._require_launcher().launch_game)

    # {
    #   "責務": "開いているプロジェクトを検証してプレイテストを起動し、実行中なら再起動する（エディターと同じ共通導線）。画面を止めずにワーカーで行う",
    #   "処理": [
    #     "1: このプロジェクトが起動中か停止中なら何もしない（二重起動を防ぐ）",
    #     "2: 押した時点の起動元と実行方式を固定し、playtest_ui.start_playtest でワーカーに起動を任せる",
    #     "3: ボタンを無効にして状態を表示し、完了の確認を予約する"
    #   ],
    #   "引数": [],
    #   "戻り値": [],
    #   "副作用": "ワーカーを1つ起動する。完了したらゲームを起動し、前回分を止める（UIスレッドでは待たない）",
    #   "エラー": "検証エラー・起動失敗は完了時に playtest_ui が画面に出す。例外は送出しない"
    # }
    def _playtest(self) -> None:
        origin = self._origin("プレイテスト")
        if origin.root in self._playtest_futures or origin.root in self._stop_futures:
            return
        future = playtest_ui.start_playtest(origin.root, self._runtime.get())
        self._playtest_futures[origin.root] = future
        self._sync_playtest_buttons()
        self.status.set("検証してプレイテストを起動しています")
        self._schedule_start_check(origin, future)

    # {
    #   "責務": "ワーカーで進めているプレイテストの起動が終わったかを、UIスレッドで定期的に確かめる",
    #   "処理": "START_CHECK_MS 後に _check_playtest を呼ぶ予約を、完了確認の集合で管理する。画面を離れても取り消さない",
    #   "引数": {"origin": "起動元", "future": "確認する起動の Future"},
    #   "戻り値": [],
    #   "副作用": "root.after で確認を1つ予約する"
    # }
    def _schedule_start_check(self, origin: LaunchOrigin, future: Future[PlaytestResult]) -> None:
        self._monitor.after_check(START_CHECK_MS, lambda: self._check_playtest(origin, future))

    # {
    #   "責務": "起動の完了を受け取り、起動元を付けて結果を出し、起動したゲームの終了監視へ渡す（UIスレッドで呼ぶ）",
    #   "処理": [
    #     "1: 起動元の今の Future でなければ無視する",
    #     "2: 未完了なら再予約する",
    #     "3: 完了なら Future を外し、playtest_ui.report_start_result で起動元の名前とパスを付けて結果を出す",
    #     "4: 起動できていれば起動監視に渡し、表示中のプロジェクトのボタンと状態を合わせる"
    #   ],
    #   "引数": {"origin": "起動元", "future": "確認する起動の Future"},
    #   "戻り値": [],
    #   "副作用": "状態表示・ボタン・診断やエラーの画面を変える。起動監視を予約することがある"
    # }
    def _check_playtest(self, origin: LaunchOrigin, future: Future[PlaytestResult]) -> None:
        if self._playtest_futures.get(origin.root) is not future:
            return
        if not future.done():
            self._schedule_start_check(origin, future)
            return
        del self._playtest_futures[origin.root]
        self._sync_playtest_buttons()
        result = playtest_ui.report_start_result(
            self.root, origin.root, self.status, future, origin=origin.label()
        )
        if result is not None and result.launched is not None:
            self._monitor.watch_launch(origin, result.launched, announced=False)
        self._refresh_playtest_state()

    # {
    #   "責務": "表示中のプロジェクトが起動中か停止中なら、起動と停止のボタンを押せなくする（UIスレッドで呼ぶ）",
    #   "処理": "ホームなら何もしない。表示中のフォルダーに起動か停止の Future があれば無効、無ければ有効にする",
    #   "引数": [],
    #   "戻り値": [],
    #   "副作用": "ボタンの状態を変える"
    # }
    def _sync_playtest_buttons(self) -> None:
        if self.manifest is None:
            return
        root = self.manifest.root
        busy = root in self._playtest_futures or root in self._stop_futures
        for button in (self._playtest_button, self._stop_button):
            if button is not None:
                button.state(["disabled" if busy else "!disabled"])

    # {
    #   "責務": "表示中のプロジェクトのプレイテストを停止する（停止ボタンの操作）",
    #   "処理": [
    #     "1: 起動中か停止中なら何もしない。押した時点のプロジェクトだけを対象にする",
    #     "2: playtest_ui.start_stop_playtest で止め、完了を待つ予約を作る"
    #   ],
    #   "引数": [],
    #   "戻り値": [],
    #   "副作用": "起動中のプレイテストの子プロセスを止める。記録（tmp/playtest.json）を消す",
    #   "エラー": "止められなかった場合は playtest_ui がエラー画面を出す。例外は送出しない"
    # }
    def _stop_playtest(self) -> None:
        # 停止中・起動中の二重実行を防ぐ。停止そのものはワーカーで行い、UIスレッドは完了を待たない
        origin = self._origin("プレイテスト")
        if origin.root in self._playtest_futures or origin.root in self._stop_futures:
            return
        future = playtest_ui.start_stop_playtest(origin.root)
        self._stop_futures[origin.root] = future
        self._sync_playtest_buttons()
        self.status.set("プレイテストを停止しています")
        self._schedule_stop_check(origin, future)

    # {
    #   "責務": "ワーカーで進めている停止が終わったかを、UIスレッドで定期的に確かめる",
    #   "処理": "STOP_CHECK_MS 後に _check_stop を呼ぶ予約を、完了確認の集合で管理する",
    #   "引数": {"origin": "起動元", "future": "停止の結果を受ける Future"},
    #   "戻り値": [],
    #   "副作用": "root.after で確認を予約する"
    # }
    def _schedule_stop_check(self, origin: LaunchOrigin, future: Future[bool]) -> None:
        self._monitor.after_check(STOP_CHECK_MS, lambda: self._check_stop(origin, future))

    # {
    #   "責務": "停止の完了を受け取り、起動元を付けて結果を出し、ボタンを押せる状態へ戻す",
    #   "処理": [
    #     "1: 起動元の今の Future でなければ無視する",
    #     "2: 未完了なら再予約する",
    #     "3: 完了なら結果を報告し、表示中のプロジェクトのボタンと状態を合わせる"
    #   ],
    #   "引数": {"origin": "起動元", "future": "確認する停止の Future"},
    #   "戻り値": [],
    #   "副作用": "状態表示・ボタン・エラー画面を変える"
    # }
    def _check_stop(self, origin: LaunchOrigin, future: Future[bool]) -> None:
        if self._stop_futures.get(origin.root) is not future:
            return
        if not future.done():
            self._schedule_stop_check(origin, future)
            return
        del self._stop_futures[origin.root]
        self._sync_playtest_buttons()
        playtest_ui.report_stop_result(self.root, self.status, future, origin=origin.label())
        self._refresh_playtest_state()

    # {
    #   "責務": "表示中のプロジェクトのプレイテストが起動中か停止中かを確かめ、状態表示の文言を合わせる",
    #   "処理": "ホームなら何もしない。playtest_ui.playtest_running で記録とpidの生存を確かめ、文言を変数へ入れる",
    #   "引数": [],
    #   "戻り値": [],
    #   "副作用": "状態表示の変数を変える。ゲームが自分で終了していれば停止中になる"
    # }
    def _refresh_playtest_state(self) -> None:
        if self.manifest is None:
            return
        running = playtest_ui.playtest_running(self.manifest.root)
        self._playtest_state.set(PLAYTEST_RUNNING_TEXT if running else PLAYTEST_STOPPED_TEXT)

    # {
    #   "責務": "プレイテストの状態表示を一定間隔で更新し続ける（ゲームの自己終了を反映するため）",
    #   "処理": "delay_ms 後に _refresh_playtest_state を呼び、次は PLAYTEST_POLL_MS 後に予約する。予約は状態確認の集合で管理し、作業画面を離れる時に取り消す",
    #   "引数": {"delay_ms": "次の確認までの時間（ミリ秒）"},
    #   "戻り値": [],
    #   "副作用": "root.after で定期処理を1つ予約する"
    # }
    def _schedule_playtest_poll(self, delay_ms: int = PLAYTEST_POLL_MS) -> None:
        def check() -> None:
            # 確認でOSErrorが出ても、次の確認は必ず予約し続ける
            try:
                self._refresh_playtest_state()
            finally:
                self._schedule_playtest_poll()

        self._monitor.after_state(delay_ms, check)

    # {
    #     "責務": "Godot版の準備を別スレッドで始め、画面を止めずに完了を待つ",
    #     "処理": [
    #       "1: 準備中なら何もしない（二重起動を防ぐ）",
    #       "2: 準備を非同期で依頼し、ボタンを無効にして状態を表示する",
    #       "3: 完了確認を定期実行に登録する"
    #     ],
    #     "引数": [],
    #     "戻り値": [],
    #     "副作用": [
    #       "準備用のworkerを1つ起動する。まだゲームは起動しない"
    #     ],
    #     "エラー": [
    #       "準備の同期的な拒否（標準以外のプロジェクトなど）は、画面のエラーとして表示する"
    #     ]
    # }
    def _launch_godot(self) -> None:
        if self._godot_future is not None:
            return
        try:
            future = self._require_launcher().prepare_godot_async()
        except (OSError, ValueError) as exc:
            messagebox.showerror(
                "起動できません", f"Godot版を起動できませんでした。\n{_godot_error_text(exc)}"
            )
            self.status.set("Godot版の起動に失敗しました")
            return
        self._godot_future = future
        if self._run_button is not None:
            self._run_button.state(["disabled"])
        self.status.set("Godot版を準備しています")
        self._schedule_godot_check(future)

    # {
    #   "責務": "Godot準備の完了を、一定間隔で確かめる予約を作る",
    #   "処理": "100ミリ秒後に _check_godot を呼ぶ予約を、状態確認の集合で管理する（画面を離れると取り消す）",
    #   "引数": {"future": "確認する準備の Future"},
    #   "戻り値": [],
    #   "副作用": "root.after で確認を1つ予約する"
    # }
    def _schedule_godot_check(self, future: Future[GodotInvocation]) -> None:
        self._monitor.after_state(100, lambda: self._check_godot(future))

    # {
    #     "責務": "Godot準備の完了を確認し、成功ならゲームを起動して既存の監視へ渡す",
    #     "処理": [
    #       "1: 選択が変わって破棄された準備なら何もしない",
    #       "2: 未完了なら再び確認を予約する",
    #       "3: 失敗ならエラーを表示する。成功なら準備済みの内容でGodotを起動し、終了コードの監視を始める"
    #     ],
    #     "引数": {
    #       "future": "準備の結果"
    #     },
    #     "戻り値": [],
    #     "副作用": [
    #       "Godotの子プロセスを起動する。ボタンを再び有効にする"
    #     ],
    #     "エラー": [
    #       "準備の失敗・起動の失敗は、状態表示とエラー画面で知らせる。Pythonゲームへ切り替えない"
    #     ]
    # }
    def _check_godot(self, future: Future[GodotInvocation]) -> None:
        if future is not self._godot_future:
            return
        if not future.done():
            self._schedule_godot_check(future)
            return
        self._godot_future = None
        if self._run_button is not None:
            self._run_button.state(["!disabled"])
        label = "Godot版"
        try:
            invocation = future.result()
            launched = self._require_launcher().launch_prepared_godot(invocation)
        except (OSError, ValueError) as exc:
            messagebox.showerror(
                "起動できません",
                f"{label}を起動できませんでした。\n{_godot_error_text(exc)}",
                parent=self.root,
            )
            self.status.set(f"{label}の起動に失敗しました")
            return
        self._watch(self._origin(label), launched)

    # {
    #   "責務": "起動したプロセスを、起動元を付けて終了監視へ渡す",
    #   "処理": "状態表示を起動の確認中にして、監視を予約する",
    #   "引数": {"origin": "起動元", "launched": "起動したプロセス"},
    #   "戻り値": [],
    #   "副作用": "状態表示を変え、確認を予約する"
    # }
    def _watch(self, origin: LaunchOrigin, launched: LaunchedProcess) -> None:
        self.status.set(f"{origin.label()}の起動を確認しています")
        self._monitor.watch_launch(origin, launched, announced=False)

    # {
    #   "責務": "エディターを起動する（エディターのボタンと診断の操作の共通入口）",
    #   "処理": "editor_id の定義の表示名を使い、_run にエディターの起動を渡す",
    #   "引数": {"editor_id": "起動するエディターのID"},
    #   "戻り値": []
    # }
    def _launch_editor(self, editor_id: str) -> None:
        editor = self._require_manifest().editor(editor_id)
        self._run(editor.label, lambda: self._require_launcher().launch_editor(editor_id))

    # {
    #   "責務": "起動の関数を実行し、起動を確認する監視へ渡す（ゲーム・エディターの共通導線）",
    #   "処理": "action を呼び、OSError なら画面に出す。成功なら実行中の確認を予約する",
    #   "引数": {
    #     "label": "画面に出す対象の名前",
    #     "action": "プロセスを起動して LaunchedProcess を返す関数"
    #   },
    #   "戻り値": [],
    #   "副作用": "状態表示を変え、起動の確認を予約する。起動できなければエラー画面を出す",
    #   "エラー": "OSError は画面に出す。例外は送出しない"
    # }
    def _run(self, label: str, action: Callable[[], LaunchedProcess]) -> None:
        try:
            launched = action()
        except OSError as exc:
            messagebox.showerror("起動できません", f"{label}を起動できませんでした。\n{exc}")
            self.status.set(f"{label}の起動に失敗しました")
            return
        # Popen success is not proof that imports/validation/startup succeeded.
        # Keep the GUI responsive and monitor the child's actual exit status.
        self._watch(self._origin(label), launched)

    # {
    #   "責務": "起動担当を返す（show の後に使う前提の確認）",
    #   "処理": "launcher が None なら例外にし、あれば返す",
    #   "引数": [],
    #   "戻り値": [
    #     "launcher: 開いているプロジェクトの起動担当"
    #   ],
    #   "エラー": "show より前に呼ばれた場合は RuntimeError"
    # }
    def _require_launcher(self) -> ProcessLauncher:
        if self.launcher is None:
            raise RuntimeError("作業画面に起動担当が設定されていません")
        return self.launcher
