from __future__ import annotations

import functools
import tkinter as tk
from concurrent.futures import Future
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

from . import playtest_ui, ui_theme
from .diagnostics_dialog import show_diagnostics, summary_text
from .godot_runner import GodotInvocation
from .manifest_loader import load_project_manifest
from .playtest import GODOT, PYTHON, PlaytestResult
from .process_launcher import LaunchedProcess, ProcessLauncher
from .project_creator import DEFAULT_TEMPLATE_ID, ProjectCreator, TemplateError
from .project_diagnostics import ERROR, diagnose_project
from .project_manifest import ProjectManifest
from .template_dialog import choose_template

# プレイテストの状態表示の文言と、状態を確かめる間隔（ミリ秒）
PLAYTEST_RUNNING_TEXT = "プレイテスト: 起動中"
PLAYTEST_STOPPED_TEXT = "プレイテスト: 停止中"
PLAYTEST_POLL_MS = 1000
# 停止の完了を確かめる間隔（ミリ秒）
STOP_CHECK_MS = 100
# 実行方式の選択部品に出す名前
RUNTIME_LABELS = {GODOT: "Godot版", PYTHON: "Python版"}
# 起動（検証・再起動・起動）の完了を確かめる間隔（ミリ秒）
START_CHECK_MS = 100


# {
#   責務: [
#     MainWindow: エンジンの画面を描き、マニフェストで定義された操作（エディター・ゲーム・プレイテスト・プロジェクト作成など）を担当する
#   ]
#   フィールド: [
#     root: 親のTkウィンドウ
#     manifest: 現在開いているプロジェクトの定義
#     launcher: プロセス起動の担当
#     project_creator: テンプレートからの作成担当
#     status: 状態表示の変数
#     _playtest_state: プレイテストの表示文言の変数（起動中・停止中）
#     _runtime: 選んでいる実行方式の変数（画面を作り直すと定義の先頭に戻る）
#     _runtime_buttons: 実行方式の選択部品（選択肢が1つなら空）
#     _godot_future: Godot起動の準備の結果（無ければ None）
#     _playtest_future: プレイテスト起動の結果（無ければ None）
#     _stop_future: プレイテスト停止の結果（無ければ None）
#   ]
# }
class MainWindow:
    """Render the project actions exposed by an engine manifest."""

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
        self._launch_poll_ids: set[str] = set()
        # プレイテストの状態表示の定期確認。起動待ちの監視とは分けて管理する
        self._state_poll_ids: set[str] = set()
        # 実行中のGodot準備。選択や画面が変わったら破棄し、起動しない
        self._godot_future: Future[GodotInvocation] | None = None
        self._run_button: ttk.Button | None = None
        # 選んでいる実行方式と、その選択部品。値は _build で定義の先頭にする
        self._runtime = tk.StringVar()
        self._runtime_buttons: dict[str, ttk.Radiobutton] = {}
        # プレイテストの起動中・停止中の表示。画面を作り直しても同じ変数を使う
        self._playtest_state = tk.StringVar(value=PLAYTEST_STOPPED_TEXT)
        # ワーカーで進めているプレイテストの停止と、そのボタン（停止中は押せない）
        self._stop_future: Future[bool] | None = None
        self._stop_button: ttk.Button | None = None
        # ワーカーで進めているプレイテストの起動と、そのボタン（起動中は押せない）
        self._playtest_future: Future[PlaytestResult] | None = None
        self._playtest_button: ttk.Button | None = None
        ui_theme.apply(self.root)
        self.root.bind("<Destroy>", self._cancel_launch_polls, add="+")
        self._build()
        self._schedule_playtest_poll()

    # {
    #   "責務": "プロジェクト画面の部品（実行・編集・検証のボタン群）を組み立てる",
    #   "処理": "定義の内容に応じて部品を作る。実行方式は定義の先頭を選んだ状態にし、選択肢が2つ以上の時だけ選択部品を出す。編集ボタンは functools.partial で editor.id を束縛する",
    #   "引数": [],
    #   "戻り値": [],
    #   "エラー": "なし（部品の生成で例外が出た場合はそのまま送出する）"
    # }
    def _build(self) -> None:
        self.root.title(f"{self.manifest.name} - エンジン")
        self.root.minsize(460, 300)
        frame = ttk.Frame(self.root, padding=24)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text=self.manifest.name, style=ui_theme.TITLE_LABEL).pack(
            anchor="w", pady=(0, 4)
        )
        ttk.Label(
            frame, text=f"type: {self.manifest.project_type}", style=ui_theme.MUTED_LABEL
        ).pack(anchor="w", pady=(0, 4))
        ttk.Label(frame, text=str(self.manifest.root), style=ui_theme.MUTED_LABEL).pack(
            anchor="w", pady=(0, 20)
        )
        # 選択は保存せず、画面を作るたびに定義の先頭へ戻す
        self._runtime.set(self.manifest.runtimes[0])
        self._runtime_buttons = {}
        if len(self.manifest.runtimes) > 1:
            choices = ttk.Frame(frame)
            choices.pack(fill="x", pady=(0, 4))
            ttk.Label(choices, text="実行方式").pack(side="left", padx=(0, 12))
            for runtime in self.manifest.runtimes:
                button = ttk.Radiobutton(
                    choices, text=RUNTIME_LABELS[runtime], value=runtime, variable=self._runtime
                )
                button.pack(side="left", padx=(0, 12))
                self._runtime_buttons[runtime] = button
        self._run_button = ttk.Button(frame, text="ゲームを実行", command=self._run_selected)
        self._run_button.pack(fill="x", pady=4)
        for editor in self.manifest.editors:
            ttk.Button(
                frame,
                text=editor.label,
                command=functools.partial(self._launch_editor, editor.id),
            ).pack(fill="x", pady=4)
        self._playtest_button = ttk.Button(
            frame, text="プレイテスト（再起動）", command=self._playtest
        )
        self._playtest_button.pack(fill="x", pady=4)
        if self._playtest_future is not None or self._stop_future is not None:
            # 起動・停止の途中で画面を作り直しても、その間は押せないままにする
            self._playtest_button.state(["disabled"])
        self._stop_button = ttk.Button(
            frame, text="プレイテストを停止", command=self._stop_playtest
        )
        self._stop_button.pack(fill="x", pady=4)
        if self._stop_future is not None or self._playtest_future is not None:
            # 停止の途中で画面を作り直しても、停止中は押せないままにする
            self._stop_button.state(["disabled"])
        ttk.Label(frame, textvariable=self._playtest_state, style=ui_theme.MUTED_LABEL).pack(
            anchor="w", pady=(0, 4)
        )
        ttk.Separator(frame).pack(fill="x", pady=16)
        ttk.Button(frame, text="プロジェクトを検証", command=self._diagnose_project).pack(
            fill="x", pady=4
        )
        ttk.Button(frame, text="プロジェクトを開く", command=self._open_project).pack(
            fill="x", pady=4
        )
        ttk.Button(frame, text="新規プロジェクトを作成", command=self._create_project).pack(
            fill="x", pady=4
        )
        ttk.Separator(frame).pack(fill="x", pady=16)
        ttk.Label(frame, textvariable=self.status, style=ui_theme.STATUS_LABEL).pack(anchor="w")

    # {
    #   責務: [
    #     _diagnose_project: 開いているプロジェクトをまとめて診断し、結果を一覧で見せる
    #   ]
    #   処理: [
    #     1: 診断を実行する（ファイルは書き換えない）
    #     2: 対応するエディターを今の engine_project.json で調べるため、定義を読み直す（失敗時は起動時の定義）
    #     3: 起動時の定義に含まれるIDだけを起動できるものとして、診断のウィンドウへ渡す
    #     4: 状態表示に件数を出し、診断の一覧を開く
    #   ]
    #   引数: []
    #   戻り値: []
    #   副作用: [
    #     診断のウィンドウを開く
    #   ]
    # }
    def _diagnose_project(self) -> None:
        diagnostics = diagnose_project(self.manifest.root / "engine_project.json")
        has_error = any(item.severity == ERROR for item in diagnostics)
        self.status.set(f"診断: {summary_text(diagnostics)}")
        diagnosis_manifest = self._reload_manifest_for_diagnosis()
        # ランチャーは起動時の定義でエディターを起動するため、起動できるのは起動時にもあるIDだけ
        startup_ids = {editor.id for editor in self.manifest.editors}
        launchable_ids = frozenset(
            editor.id for editor in diagnosis_manifest.editors if editor.id in startup_ids
        )
        show_diagnostics(
            self.root,
            self.manifest.name,
            diagnostics,
            manifest=diagnosis_manifest,
            open_editor=self._launch_editor,
            launchable_ids=launchable_ids,
        )
        if has_error:
            self.status.set(f"診断: {summary_text(diagnostics)}（起動前に直してください）")

    # {
    #   責務: [
    #     _reload_manifest_for_diagnosis: 診断の対応付けに使う、今の engine_project.json の定義を返す
    #   ]
    #   処理: [
    #     1: engine_project.json を読み直す
    #     2: 読めない・不正な場合は、画面を落とさず起動時の定義を返す
    #   ]
    #   引数: []
    #   戻り値: [
    #     manifest: 読み直した定義、または読み直せなかった時は起動時の定義
    #   ]
    #   副作用: [
    #     なし（ファイルは書き換えない）
    #   ]
    # }
    def _reload_manifest_for_diagnosis(self) -> ProjectManifest:
        try:
            return load_project_manifest(self.manifest.root / "engine_project.json")
        except Exception:
            # 壊れた定義で画面を落とさない。対応は起動時の定義で調べる
            return self.manifest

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

    def _launch_game(self) -> None:
        self._run("ゲーム", self.launcher.launch_game)

    # {
    #   "責務": "開いているプロジェクトを検証してプレイテストを起動し、実行中なら再起動する（エディターと同じ共通導線）。画面を止めずにワーカーで行う",
    #   "処理": [
    #     "1: 起動中（起動・停止のどちらか）なら何もしない（二重起動を防ぐ）",
    #     "2: 押した時点の self.manifest.root と選んでいる実行方式を固定し、playtest_ui.start_playtest でワーカーに起動を任せる",
    #     "3: ボタンを無効にして状態を表示し、完了の確認を after に登録する"
    #   ],
    #   "引数": [],
    #   "戻り値": [],
    #   "副作用": "ワーカーを1つ起動する。完了したらゲームを起動し、前回分を止める（UIスレッドでは待たない）",
    #   "エラー": "検証エラー・起動失敗は完了時に playtest_ui が画面に出す。例外は送出しない"
    # }
    def _playtest(self) -> None:
        if self._playtest_future is not None or self._stop_future is not None:
            return
        future = playtest_ui.start_playtest(self.manifest.root, self._runtime.get())
        self._playtest_future = future
        self._set_playtest_buttons_enabled(False)
        self.status.set("検証してプレイテストを起動しています")
        self._schedule_start_check(future)

    # {
    #   "責務": "ワーカーで進めているプレイテストの起動が終わったかを、UIスレッドで定期的に確かめる",
    #   "処理": "root.after で _check_playtest を予約し、予約IDは既存の監視と同じ集合で管理する。画面を閉じる時に取り消される",
    #   "引数": {"future": "確認する起動の Future"},
    #   "戻り値": [],
    #   "副作用": "root.after で確認を1つ予約する"
    # }
    def _schedule_start_check(self, future: Future[PlaytestResult]) -> None:
        def check() -> None:
            self._state_poll_ids.discard(callback_id)
            self._check_playtest(future)

        callback_id = self.root.after(START_CHECK_MS, check)
        self._state_poll_ids.add(callback_id)

    # {
    #   "責務": "起動の完了を受け取り、結果を出し、起動したゲームの終了監視へ渡す（UIスレッドで呼ぶ）",
    #   "処理": [
    #     "1: 押し直された古い Future は無視する",
    #     "2: 未完了なら再予約する",
    #     "3: 完了なら Future を外してボタンを戻し、playtest_ui.report_start_result で結果を出す",
    #     "4: 起動できていれば既存の起動監視に渡し、状態表示を今の記録に合わせる"
    #   ],
    #   "引数": {"future": "確認する起動の Future"},
    #   "戻り値": [],
    #   "副作用": "状態表示・ボタン・診断やエラーの画面を変える。起動監視を予約することがある"
    # }
    def _check_playtest(self, future: Future[PlaytestResult]) -> None:
        if future is not self._playtest_future:
            return
        if not future.done():
            self._schedule_start_check(future)
            return
        self._playtest_future = None
        self._set_playtest_buttons_enabled(True)
        result = playtest_ui.report_start_result(self.root, self.manifest.root, self.status, future)
        if result is not None and result.launched is not None:
            self._schedule_launch_poll(
                f"プレイテスト（{self.manifest.name}）", result.launched, announced=False
            )
        self._refresh_playtest_state()

    # {
    #   "責務": "プレイテストの起動・停止のボタンを、実行中は押せない状態にする（UIスレッドで呼ぶ）",
    #   "処理": "ボタンが作られていれば、enabled が True なら有効に、False なら無効にする。停止中の判定は押下側で行う",
    #   "引数": {"enabled": "ボタンを押せるならTrue"},
    #   "戻り値": [],
    #   "副作用": "ボタンの状態を変える"
    # }
    def _set_playtest_buttons_enabled(self, enabled: bool) -> None:
        state = "!disabled" if enabled else "disabled"
        for button in (self._playtest_button, self._stop_button):
            if button is not None:
                button.state([state])

    # {
    #   "責務": "起動中のプレイテストを停止し、状態表示を更新する（停止ボタンの操作）",
    #   "処理": [
    #     "1: 押した時点の self.manifest.root を対象にし、エンジンが起動したプレイテストだけを止める",
    #     "2: playtest_ui.stop_playtest で止め、結果を状態表示に出す",
    #     "3: 状態表示を今の記録に合わせて更新する"
    #   ],
    #   "引数": [],
    #   "戻り値": [],
    #   "副作用": "起動中のプレイテストの子プロセスを止める。記録（tmp/playtest.json）を消す",
    #   "エラー": "止められなかった場合は playtest_ui がエラー画面を出す。例外は送出しない"
    # }
    def _stop_playtest(self) -> None:
        # 停止中・起動中の二重実行を防ぐ。停止そのものはワーカーで行い、UIスレッドは完了を待たない
        if self._stop_future is not None or self._playtest_future is not None:
            return
        self._stop_future = playtest_ui.start_stop_playtest(self.manifest.root)
        self._set_playtest_buttons_enabled(False)
        self.status.set("プレイテストを停止しています")
        self._schedule_stop_check(self._stop_future)

    # {
    #   "責務": "ワーカーで進めている停止が終わったかを、UIスレッドで定期的に確かめる",
    #   "処理": "完了していれば結果を状態表示へ出し、ボタンを戻して状態を更新する。未完了なら次の確認を予約する",
    #   "引数": {"future": "停止の結果を受ける Future"},
    #   "戻り値": [],
    #   "副作用": "root.after で確認を予約する。完了時は状態表示とボタンを変える"
    # }
    def _schedule_stop_check(self, future: Future[bool]) -> None:
        def check() -> None:
            self._state_poll_ids.discard(callback_id)
            self._check_stop(future)

        callback_id = self.root.after(STOP_CHECK_MS, check)
        self._state_poll_ids.add(callback_id)

    # {
    #   "責務": "停止の完了を受け取り、結果を出してボタンを押せる状態へ戻す",
    #   "処理": [
    #     "1: 押し直された古い Future は無視する",
    #     "2: 未完了なら再予約する",
    #     "3: 完了なら結果を報告し、ボタンを戻し、状態表示を更新する"
    #   ],
    #   "引数": {"future": "確認する停止の Future"},
    #   "戻り値": [],
    #   "副作用": "状態表示・ボタン・エラー画面を変える"
    # }
    def _check_stop(self, future: Future[bool]) -> None:
        if future is not self._stop_future:
            return
        if not future.done():
            self._schedule_stop_check(future)
            return
        self._stop_future = None
        self._set_playtest_buttons_enabled(True)
        playtest_ui.report_stop_result(self.root, self.status, future)
        self._refresh_playtest_state()

    # {
    #   "責務": "プレイテストが起動中か停止中かを確かめ、状態表示の文言を合わせる",
    #   "処理": "playtest_ui.playtest_running で記録とpidの生存を確かめ、起動中・停止中の文言を変数へ入れる",
    #   "引数": [],
    #   "戻り値": [],
    #   "副作用": "状態表示の変数を変える。ゲームが自分で終了していれば停止中になる"
    # }
    def _refresh_playtest_state(self) -> None:
        running = playtest_ui.playtest_running(self.manifest.root)
        self._playtest_state.set(PLAYTEST_RUNNING_TEXT if running else PLAYTEST_STOPPED_TEXT)

    # {
    #   "責務": "プレイテストの状態表示を一定間隔で更新し続ける（ゲームの自己終了を反映するため）",
    #   "処理": "PLAYTEST_POLL_MS ごとに _refresh_playtest_state を呼び、次の確認を予約する。予約IDは既存の監視と同じ集合で管理し、画面を閉じる時に止める",
    #   "引数": [],
    #   "戻り値": [],
    #   "副作用": "root.after で定期処理を1つ予約する"
    # }
    def _schedule_playtest_poll(self) -> None:
        def check() -> None:
            self._state_poll_ids.discard(callback_id)
            # 確認でOSErrorが出ても、次の確認は必ず予約し続ける
            try:
                self._refresh_playtest_state()
            finally:
                self._schedule_playtest_poll()

        callback_id = self.root.after(PLAYTEST_POLL_MS, check)
        self._state_poll_ids.add(callback_id)

    # {
    #   責務: [
    #     _launch_godot: Godot版の準備を別スレッドで始め、画面を止めずに完了を待つ
    #   ]
    #   処理: [
    #     1: 準備中なら何もしない（二重起動を防ぐ）
    #     2: 準備を非同期で依頼し、ボタンを無効にして状態を表示する
    #     3: 完了確認を定期実行に登録する
    #   ]
    #   引数: []
    #   戻り値: []
    #   副作用: [
    #     準備用のworkerを1つ起動する。まだゲームは起動しない
    #   ]
    #   エラー: [
    #     準備の同期的な拒否（標準以外のプロジェクトなど）は、画面のエラーとして表示する
    #   ]
    # }
    def _launch_godot(self) -> None:
        if self._godot_future is not None:
            return
        try:
            future = self.launcher.prepare_godot_async()
        except (OSError, ValueError) as exc:
            messagebox.showerror("起動できません", f"Godot版を起動できませんでした。\n{exc}")
            self.status.set("Godot版の起動に失敗しました")
            return
        self._godot_future = future
        if self._run_button is not None:
            self._run_button.state(["disabled"])
        self.status.set("Godot版を準備しています")
        self._schedule_godot_check(future)

    def _schedule_godot_check(self, future: Future[GodotInvocation]) -> None:
        def check() -> None:
            self._launch_poll_ids.discard(callback_id)
            self._check_godot(future)

        callback_id = self.root.after(100, check)
        self._launch_poll_ids.add(callback_id)

    # {
    #   責務: [
    #     _check_godot: Godot準備の完了を確認し、成功ならゲームを起動して既存の監視へ渡す
    #   ]
    #   処理: [
    #     1: 選択が変わって破棄された準備なら何もしない
    #     2: 未完了なら再び確認を予約する
    #     3: 失敗ならエラーを表示する。成功なら準備済みの内容でGodotを起動し、終了コードの監視を始める
    #   ]
    #   引数: [
    #     future: 準備の結果
    #   ]
    #   戻り値: []
    #   副作用: [
    #     Godotの子プロセスを起動する。ボタンを再び有効にする
    #   ]
    #   エラー: [
    #     準備の失敗・起動の失敗は、状態表示とエラー画面で知らせる。Pythonゲームへ切り替えない
    #   ]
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
            launched = self.launcher.launch_prepared_godot(invocation)
        except (OSError, ValueError) as exc:
            messagebox.showerror(
                "起動できません", f"{label}を起動できませんでした。\n{exc}", parent=self.root
            )
            self.status.set(f"{label}の起動に失敗しました")
            return
        target = f"{label}（{self.manifest.name}）"
        self.status.set(f"{target}の起動を確認しています")
        self._schedule_launch_poll(target, launched, announced=False)

    def _launch_editor(self, editor_id: str) -> None:
        editor = self.manifest.editor(editor_id)
        self._run(editor.label, lambda: self.launcher.launch_editor(editor_id))

    def _run(self, label: str, action) -> None:
        try:
            launched = action()
        except OSError as exc:
            messagebox.showerror("起動できません", f"{label}を起動できませんでした。\n{exc}")
            self.status.set(f"{label}の起動に失敗しました")
            return
        # Popen success is not proof that imports/validation/startup succeeded.
        # Keep the GUI responsive and monitor the child's actual exit status.
        target = f"{label}（{self.manifest.name}）"
        self.status.set(f"{target}の起動を確認しています")
        self._schedule_launch_poll(target, launched, announced=False)

    def _schedule_launch_poll(
        self, label: str, launched: LaunchedProcess, *, announced: bool
    ) -> None:
        def check() -> None:
            self._launch_poll_ids.discard(callback_id)
            self._poll_launch(label, launched, announced=announced)

        callback_id = self.root.after(150, check)
        self._launch_poll_ids.add(callback_id)

    # {
    #   "責務": "起動したプロセスの終了を確かめ、実行中・正常終了・異常終了の表示を出す",
    #   "処理": [
    #     "1: まだ動いていれば、初回だけ実行中の表示をして再予約する",
    #     "2: エンジンが意図的に止めた（再起動・停止）プロセスなら、異常終了の画面を出さず停止の表示にする",
    #     "3: 正常終了なら終了の表示にする",
    #     "4: 勝手に異常終了したなら、終了コードとログ末尾を画面に出す"
    #   ],
    #   "引数": {
    #     "label": "画面に出す対象の名前",
    #     "launched": "起動したプロセス",
    #     "announced": "実行中の表示を出し済みかどうか"
    #   },
    #   "戻り値": [],
    #   "副作用": "状態表示を変える。動いている間は次の確認を予約する。異常終了時はエラー画面を出す",
    #   "エラー": "ログを読めない場合はその旨を画面に出す。例外は送出しない"
    # }
    def _poll_launch(self, label: str, launched: LaunchedProcess, *, announced: bool) -> None:
        exit_code = launched.poll()
        if exit_code is None:
            if not announced:
                self.status.set(f"{label}を実行中です")
            self._schedule_launch_poll(label, launched, announced=True)
            return
        # 再起動・停止でエンジンが止めたものは、異常終了として扱わない
        if launched.consume_engine_stop():
            self.status.set(f"{label}を止めました")
            return
        if exit_code == 0:
            self.status.set(f"{label}が終了しました")
            return
        self.status.set(f"{label}が異常終了しました（終了コード: {exit_code}）")
        try:
            detail = launched.log_tail().strip() or "ログ出力はありません。"
        except OSError as exc:
            detail = f"ログを読み取れませんでした: {exc}"
        messagebox.showerror(
            "実行に失敗しました",
            f"{label}が異常終了しました。\n終了コード: {exit_code}\n"
            f"ログ: {launched.log_path}\n\n{detail}",
            parent=self.root,
        )

    def _cancel_launch_polls(self, event) -> None:
        if event.widget is not self.root:
            return
        for callback_id in self._launch_poll_ids:
            self.root.after_cancel(callback_id)
        self._launch_poll_ids.clear()
        for callback_id in self._state_poll_ids:
            self.root.after_cancel(callback_id)
        self._state_poll_ids.clear()
        # Preserve the previous behavior: closing the engine does not kill
        # independently running games/editors; their logs remain on disk.

    # {
    #   責務: [
    #     open_project: 指定した engine_project.json を読み込み、その定義で画面を作り直す
    #   ]
    #   処理: [
    #     1: load_project_manifest で検証して読む
    #     2: 画面の選択を切り替える（古い準備や起動の結果は捨てる）
    #     3: 状態表示を開いたプロジェクトのフォルダーにする
    #   ]
    #   引数: [
    #     manifest_path: 開く engine_project.json のパス
    #   ]
    #   戻り値: []
    #   エラー: [
    #     OSError: 読めない場合
    #     ValueError: 形式が不正な場合（呼び出し側で表示する）
    #   ]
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

    def _set_project(self, manifest: ProjectManifest) -> None:
        # 選択が変わる前の準備結果は捨てる（古い選択でゲームを起動しない）
        if self._godot_future is not None:
            self._godot_future.cancel()
            self._godot_future = None
        self._run_button = None
        # 起動中のプレイテストの結果は、古い選択の結果として捨てる（起動監視も予約しない）
        self._playtest_future = None
        self._playtest_button = None
        self.manifest = manifest
        self.launcher = ProcessLauncher(manifest)
        for child in self.root.winfo_children():
            child.destroy()
        self._build()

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
