# engine の仕様索引

このファイルは `tools/spec/generate_spec_index.py` が生成する。直接編集せず、宣言の直前のJSON風コメントを直してから再生成する。

対象: `engine/` の公開するクラス・メソッド・関数。コードは import せず、ASTと行の読み取りだけで集めている。

## `engine/atomic_write.py`

### `engine.atomic_write.write_text_atomic`

- 種類: function
- シグネチャ: `def write_text_atomic(path: Path, text: str, encoding: str='utf-8') -> None`
- 場所: `engine/atomic_write.py:34`
- 責務: write_text_atomic: テキストを同じフォルダーの一時ファイルに書き、置き換えで保存先へ差し替える
- 処理:
  - 1: 保存先と同じフォルダーに、名前の重ならない一時ファイルを作る
  - 2: 一時ファイルへ text を書く（改行・エンコードは Path.write_text と同じ）
  - 3: 保存先が既にあれば権限を引き継ぎ、os.replace で差し替える
  - 4: 途中で失敗したら一時ファイルを消して例外をそのまま送出する
- 引数:
  - path: 保存先のファイル
  - text: 書き込む内容
  - encoding: 文字コード（既定はUTF-8）
- 戻り値: []
- 副作用:
  - 保存先を差し替える。一時ファイルを1つ作り、成功・失敗のどちらでも残さない
- エラー:
  - OSError などの書き込み・置き換えの失敗は、そのまま送出する

## `engine/character_definition.py`

### `engine.character_definition.CharacterDefinition`

- 種類: class
- シグネチャ: `class CharacterDefinition`
- 場所: `engine/character_definition.py:17`
- 責務: 1キャラクター分の検証済みの見た目・動き・持ち方の設定を保持する
- フィールド:
  - id: 会話・イベント連携用ID
  - display_name: 表示名
  - image: 画像パス
  - start_x: 開始X
  - start_y: 開始Y
  - display_height: 表示身長px
  - personality: 行動速度倍率
  - native_facing: 元画像の向き
  - bubble_y_offset: 吹き出し高さ補正
  - behavior_weights: 行動名と重み
  - carry_style: 物の持ち方

## `engine/conversation_repository.py`

### `engine.conversation_repository.ConversationRepository.normalize_step`

- 種類: method
- シグネチャ: `def normalize_step(self, raw: object) -> dict[str, str] | None`
- 場所: `engine/conversation_repository.py:83`
- 責務: 会話の段階1件を実行できる形にそろえる
- 処理: 種類ごとに必須項目を確認し、台詞の空白をまとめ、対象タグを配置物と同じ規則で整える
- 引数:
  - raw: JSONから読んだ段階
- 戻り値:
  - 正規化した段階。不正ならNone

## `engine/diagnostic_editor.py`

### `engine.diagnostic_editor.editor_id_for_diagnostic`

- 種類: function
- シグネチャ: `def editor_id_for_diagnostic(manifest: ProjectManifest, diagnostic: Diagnostic) -> str | None`
- 場所: `engine/diagnostic_editor.py:30`
- 責務: editor_id_for_diagnostic: 診断のファイルを直せるエディターのIDを、画面に依存せず返す
- 処理:
  - 1: 診断にファイルが無い、または種類が manifest_invalid（読めないマニフェストはエディターで直せない）なら対応なし（None）
  - 2: 診断のファイルをプロジェクトルートから解決する
  - 3: エディターを定義順に見て、edits のキーが指す内容のファイルが同じものを選ぶ
- 引数:
  - manifest: 読込済みのプロジェクト定義（editors と content を使う）
  - diagnostic: 対応先を調べる診断1件
- 戻り値:
  - editor_id: 対応するエディターのID。対応が無ければ None
- 副作用:
  - なし（ファイルを読まず、書き換えない）

## `engine/diagnostics_dialog.py`

### `engine.diagnostics_dialog.summary_text`

- 種類: function
- シグネチャ: `def summary_text(diagnostics: Sequence[Diagnostic]) -> str`
- 場所: `engine/diagnostics_dialog.py:27`
- 責務: summary_text: 診断の件数を、利用者に見せる1行にする
- 引数:
  - diagnostics: 診断の一覧
- 戻り値:
  - text: 問題がなければ「問題は見つかりませんでした」、あれば件数

### `engine.diagnostics_dialog.show_diagnostics`

- 種類: function
- シグネチャ: `def show_diagnostics(parent: tk.Misc, title: str, diagnostics: Sequence[Diagnostic], manifest: ProjectManifest | None=None, open_editor: Callable[[str], None] | None=None, launchable_ids: frozenset[str] | None=None) -> None`
- 場所: `engine/diagnostics_dialog.py:57`
- 責務: show_diagnostics: 診断を重大度・内容・ファイルの一覧で見せ、選んだ行の対応エディターを開けるウィンドウを開く
- 処理:
  - 1: 件数の要約と、診断の一覧（重大度・コード・説明・ファイル）を表示する
  - 2: 問題がなければ、問題がないことを明示する
  - 3: manifest があれば各行の対応エディターを調べ、選んだ行に対応がある時だけ「対応するエディターを開く」を押せるようにする
  - 4: 閉じるまで待つ
- 引数:
  - parent: 親ウィンドウ
  - title: ウィンドウの題名（プロジェクト名など）
  - diagnostics: 診断の一覧
  - manifest: 診断の対応先を調べるためのプロジェクト定義。省略時は対応なし
  - open_editor: エディターIDを受け取って起動する関数（統合画面の既存の起動を渡す）。省略時は押せない
  - launchable_ids: 起動できるエディターIDの集合。対応がこの集合に無い行は押せない。省略時は制限なし
- 戻り値: []
- 副作用:
  - モーダルウィンドウを表示する。ファイルは書き換えない。ボタンを押すとエディターを起動する

## `engine/editor_definition.py`

### `engine.editor_definition.EditorDefinition`

- 種類: class
- シグネチャ: `class EditorDefinition`
- 場所: `engine/editor_definition.py:19`
- 責務: EditorDefinition: エンジンのプロジェクトが公開する編集画面1件の定義（ID・表示名・スクリプト・直せる内容）を表す
- フィールド:
  - id: エディターの一意なID（起動や対応付けに使う）
  - label: 統合画面のボタンに出す表示名
  - script: エディターを起動するスクリプトのパス（プロジェクトルート内）
  - edits: このエディターが直せる内容のキー（content のキー）の一覧。省略時は空

## `engine/godot_runner.py`

### `engine.godot_runner.verify_godot`

- 種類: function
- シグネチャ: `def verify_godot(executable: Path) -> None`
- 場所: `engine/godot_runner.py:56`
- 責務: Godot 4の実行ファイルを起動前に検査し、非対応や失敗なら例外にする
- 処理: --version を10秒以内に実行し、終了コードと版番号の形式を確かめる。Windowsだけコンソール窓を出さない
- 引数:
  - executable: 検査するGodot実行ファイルのパス
- 戻り値: []
- エラー: 起動失敗・タイムアウト・終了コード非0・版番号不一致でRuntimeError

### `engine.godot_runner.prepare_godot_invocation_async`

- 種類: function
- シグネチャ: `def prepare_godot_invocation_async(project_path: Path, *, executable: Path | None=None, headless: bool=False, test_frames: int | None=None, seed: int | None=None, expected_manifest: ProjectManifest | None=None, evaluation_log: Path | None=None) -> Future[GodotInvocation]`
- 場所: `engine/godot_runner.py:153`
- 責務: Godotの起動準備（検証と引数の組み立て）を、呼び出し側を止めないワーカースレッドで始める
- 処理:
  - 1: 相対パスと選択中の定義を呼び出し時点で固定する
  - 2: 呼び出し側（画面ではUI）スレッドで gc.collect し、Tkオブジェクトをワーカー側で破棄させない
  - 3: デーモンスレッドで prepare_godot_invocation を実行し、結果か例外を Future に入れる
- 引数:
  - project_path: engine_project.json のパス
  - executable: Godotの実行ファイル（指定なしは自動検出）
  - headless: 画面なしで実行するか
  - test_frames: 指定フレームで終了する場合のフレーム数
  - seed: 乱数の種
  - expected_manifest: 画面で選択中の定義
  - evaluation_log: 評価ログの出力先
- 戻り値:
  - future: GodotInvocation または例外を持つ Future

## `engine/manifest_loader.py`

### `engine.manifest_loader.load_editor_edits`

- 種類: function
- シグネチャ: `def load_editor_edits(raw_edits: object) -> tuple[str, ...]`
- 場所: `engine/manifest_loader.py:42`
- 責務: load_editor_edits: エディターの edits（直せる内容のキーの一覧）を検証して読む。省略は空一覧
- 処理:
  - 1: 省略（None）なら空の一覧を返す
  - 2: 一覧でなければ、マニフェストの読込エラーにする
  - 3: 各要素を前後の空白を除いた文字列にし、空の文字列は読込エラーにする
- 引数:
  - raw_edits: マニフェストの edits の値（省略時は None）
- 戻り値:
  - keys: 検証済みのキーの一覧（順序を保持）
- エラー:
  - ValueError: 一覧でない、または空の要素がある場合

### `engine.manifest_loader.load_editor_definitions`

- 種類: function
- シグネチャ: `def load_editor_definitions(root: Path, raw_editors: object) -> tuple[EditorDefinition, ...]`
- 場所: `engine/manifest_loader.py:77`
- 責務: load_editor_definitions: マニフェストの editors を検証し、エディター定義の一覧にする
- 処理:
  - 1: 一覧でなければ読込エラーにする
  - 2: 各エディターの id・label・script を検証する（重複IDは拒否）
  - 3: 省略可能な edits を load_editor_edits で検証して定義に入れる
- 引数:
  - root: プロジェクトルート（script のパスの基準）
  - raw_editors: マニフェストの editors の値
- 戻り値:
  - editors: 検証済みのエディター定義の一覧（順序を保持）
- エラー:
  - ValueError: 形式が不正、ID重複、パスがルート外・存在しない場合

## `engine/playtest.py`

### `engine.playtest.PlaytestIdentityError`

- 種類: class
- シグネチャ: `class PlaytestIdentityError(OSError)`
- 場所: `engine/playtest.py:253`
- 責務: 前回のプレイテストを起動したものだと確かめられないときに送出し、止めずに利用者へ知らせる
- フィールド:
  - なし: メッセージだけを持つ（OSErrorと同じ扱い）

### `engine.playtest.PlaytestService.running_pid`

- 種類: method
- シグネチャ: `def running_pid(self) -> int | None`
- 場所: `engine/playtest.py:288`
- 責務: running_pid: 前回のプレイテストが今も動いていればそのpidを返す
- 戻り値:
  - pid: 動作中のpid。なければNone（記録も消す）
- 副作用:
  - 動いていない記録は削除する

### `engine.playtest.PlaytestService.is_running`

- 種類: method
- シグネチャ: `def is_running(self) -> bool`
- 場所: `engine/playtest.py:341`
- 責務: is_running: このサービスが起動したプレイテストが今動いているかを返す
- 処理:
  - 1: running_pid で記録されたpidの生存を確認する（ゲームが自分で終了していれば False）
- 戻り値:
  - running: 動作中ならTrue（bool）
- 副作用:
  - 動いていない記録は running_pid と同じく削除する

### `engine.playtest.PlaytestService.stop`

- 種類: method
- シグネチャ: `def stop(self) -> bool`
- 場所: `engine/playtest.py:364`
- 責務: stop: このサービスが起動したプレイテストを止める。他のプロセスには触れない
- 処理:
  - 1: 記録されたpidが動いていなければ何もせず False を返す
  - 2: _terminate で穏やかに止め、止まらなければ強制終了する
  - 3: まだ生きていれば記録を残して例外にする（表示を「起動中」のまま保つため）
  - 4: 止まったら記録を削除して True を返す
- 戻り値:
  - stopped: 止めたならTrue、止めるプレイテストがなければFalse（bool）
- 副作用:
  - 子プロセスを終了させ、tmp/playtest.json を削除する
- エラー:
  - 強制終了しても残った場合は OSError を送出する

### `engine.playtest.PlaytestService.start`

- 種類: method
- シグネチャ: `def start(self, runtime: str=GODOT) -> PlaytestResult`
- 場所: `engine/playtest.py:403`
- 責務: start: 検証→（実行中なら停止）→起動までを1回で行い、結果を返す
- 処理:
  - 1: プロジェクトを診断し、エラーがあれば起動せず blocked を返す
  - 2: 前回のプレイテストが動いていれば止める（常に最新の1つだけを動かす）
  - 3: 指定ランタイムで起動し、pidを記録する
- 引数:
  - runtime: godot または python
- 戻り値:
  - result: PlaytestResult
- 副作用:
  - 子プロセスを起動し、tmp/playtest.json にpidを書く。前回の子プロセスを止める
- エラー:
  - 起動の失敗は例外にせず failed で返す

## `engine/playtest_ui.py`

### `engine.playtest_ui.PlaytestLauncher.busy`

- 種類: method
- シグネチャ: `def busy(self) -> bool`
- 場所: `engine/playtest_ui.py:244`
- 責務: busy: 検証・起動が進行中かを返す（UIスレッドで呼ぶ）
- 処理:
  - 1: 結果の Future を持っているかを返す
- 引数: []
- 戻り値:
  - busy: 進行中ならTrue（bool）
- 副作用:
  - なし

### `engine.playtest_ui.PlaytestLauncher.save_and_playtest`

- 種類: method
- シグネチャ: `def save_and_playtest(self, save: Callable[[], bool]) -> None`
- 場所: `engine/playtest_ui.py:265`
- 責務: save_and_playtest: 保存に成功したときだけ、検証してプレイテストを非同期に起動する（UIスレッドで呼ぶ）
- 処理:
  - 1: 進行中なら何もせず戻る（二重押しを無視する）
  - 2: save() を呼び、Falseなら起動しない（保存失敗・取消ではゲームを起動しない）
  - 3: start_playtest で検証と起動をワーカーに任せ、状態表示を出す
  - 4: root.after で完了の確認を予約する
- 引数:
  - save: 保存処理。成功ならTrueを返す（UIスレッドで実行する）
- 戻り値: []
- 副作用:
  - 保存処理を1回呼ぶ。ワーカーを1つ起動し、after を1つ予約する。エディターの編集状態は変えない

### `engine.playtest_ui.PlaytestLauncher.cancel`

- 種類: method
- シグネチャ: `def cancel(self) -> None`
- 場所: `engine/playtest_ui.py:337`
- 責務: cancel: 進行中の確認を取り消し、結果を捨てる（UIスレッドで呼ぶ）
- 処理:
  - 1: 予約があれば after_cancel で取り消す（窓が既に壊れていれば無視する）
  - 2: 結果の Future を外し、進行中でない状態に戻す
- 引数: []
- 戻り値: []
- 副作用:
  - after を取り消す。ワーカーで進むプレイテストの起動は止めない（すでに起動したゲームは止めない）
- エラー:
  - 窓が既に壊れていた場合の tk.TclError は握りつぶす

### `engine.playtest_ui.playtest`

- 種類: function
- シグネチャ: `def playtest(root: tk.Misc, project_dir: Path, status: tk.StringVar, runtime: str=GODOT) -> PlaytestResult`
- 場所: `engine/playtest_ui.py:79`
- 責務: playtest: 検証してプレイテストを起動（実行中なら再起動）し、結果を画面に出す（同期版。エディター用）
- 処理:
  - 1: PlaytestService で検証→（実行中なら停止）→起動する。UIスレッドで完了まで待つ
  - 2: _show_result で結果を画面に出す
- 引数:
  - root: 親ウィンドウ
  - project_dir: 対象プロジェクトのフォルダー（engine_project.json がある場所）
  - status: 状態表示の変数
  - runtime: godot または python
- 戻り値:
  - result: プレイテストの結果
- 副作用:
  - ゲームの子プロセスを起動し、実行中の前回分を止める。エディターの編集状態は変えない

### `engine.playtest_ui.start_playtest`

- 種類: function
- シグネチャ: `def start_playtest(project_dir: Path, runtime: str=GODOT) -> Future[PlaytestResult]`
- 場所: `engine/playtest_ui.py:113`
- 責務: start_playtest: エンジン画面のプレイテスト起動（検証・停止・起動）を、UIスレッドの外（ワーカー）で始める
- 処理:
  - 1: PlaytestService を呼び出し側スレッドで作り、対象を固定する
  - 2: 呼び出し側（UI）スレッドで gc.collect し、閉じた画面のTk変数やTkインタープリタをワーカー側で破棄させない
  - 3: 別スレッドで start を呼ぶ。ワーカーは開始前に cancel されていないか確かめる
  - 4: 結果を受け取る Future を返す（UIスレッドは完了を after のポーリングで確かめる）
- 引数:
  - project_dir: 対象プロジェクトのフォルダー（engine_project.json がある場所）
  - runtime: godot または python
- 戻り値:
  - future: PlaytestResult を持つ Future（例外は結果として持つ）
- 副作用:
  - ワーカースレッドを1つ起動する。Tkの操作はしない

### `engine.playtest_ui.report_start_result`

- 種類: function
- シグネチャ: `def report_start_result(root: tk.Misc, project_dir: Path, status: tk.StringVar, future: Future[PlaytestResult], update_status: bool=True) -> PlaytestResult | None`
- 場所: `engine/playtest_ui.py:156`
- 責務: report_start_result: 完了した起動の結果を画面に出す（UIスレッドで呼ぶ）
- 処理:
  - 1: Future の結果を取り出す。例外（想定外の失敗を含む）はエラー画面で伝え、Noneを返す
  - 2: 正常なら _show_result で結果を画面に出し、結果を返す
- 引数:
  - root: 親ウィンドウ
  - project_dir: 対象プロジェクトのフォルダー
  - status: 状態表示の変数
  - future: start_playtest が返した、完了済みの Future
  - update_status: 状態表示を結果で上書きするか（既定はTrue。Falseなら診断・エラーの画面だけ出す）
- 戻り値:
  - result: 起動の結果。例外で失敗したときはNone
- 副作用:
  - 状態表示を変える。失敗・診断の画面を出すことがある
- エラー:
  - 例外は送出しない（エラー画面で伝える）

### `engine.playtest_ui.playtest_running`

- 種類: function
- シグネチャ: `def playtest_running(project_dir: Path) -> bool`
- 場所: `engine/playtest_ui.py:383`
- 責務: playtest_running: エンジンが起動したプレイテストが今動いているかを返す（画面の状態表示用）
- 処理:
  - 1: PlaytestService の記録とpidの生存を確認する。ゲームが自分で終了していれば停止中になる
- 引数:
  - project_dir: 対象プロジェクトのフォルダー（engine_project.json がある場所）
- 戻り値:
  - running: 起動中ならTrue（bool）
- 副作用:
  - 動いていない記録は削除される。画面は変えない

### `engine.playtest_ui.start_stop_playtest`

- 種類: function
- シグネチャ: `def start_stop_playtest(project_dir: Path) -> Future[bool]`
- 場所: `engine/playtest_ui.py:407`
- 責務: start_stop_playtest: エンジンが起動したプレイテストを止める処理を、UIスレッドの外（ワーカー）で始める
- 処理:
  - 1: PlaytestService を作る
  - 2: 呼び出し側（UI）スレッドで gc.collect し、Tkオブジェクトをワーカー側で破棄させない
  - 3: 別スレッドで stop を呼ぶ
  - 4: 結果を受け取る Future を返す（UIスレッドは完了を after のポーリングで確かめる）
- 引数:
  - project_dir: 対象プロジェクトのフォルダー（engine_project.json がある場所）
- 戻り値:
  - future: 止めたならTrue、止めるものがなければFalseを結果に持つ Future（例外は結果として持つ）
- 副作用:
  - ワーカースレッドを1つ起動する。Tkの操作はしない

### `engine.playtest_ui.report_stop_result`

- 種類: function
- シグネチャ: `def report_stop_result(root: tk.Misc, status: tk.StringVar, future: Future[bool]) -> None`
- 場所: `engine/playtest_ui.py:444`
- 責務: report_stop_result: 完了した停止の結果を状態表示に出す（UIスレッドで呼ぶ）
- 処理:
  - 1: Future の結果を取り出す。完了していることは呼び出し側が確かめている
  - 2: 止めた・止めるものがなかった・止められなかったのいずれかを状態表示に出す
  - 3: 止められなかったときはエラー画面を出す
- 引数:
  - root: 親ウィンドウ
  - status: 状態表示の変数
  - future: start_stop_playtest が返した、完了済みの Future
- 戻り値: []
- 副作用:
  - 状態表示を変える。失敗時はエラー画面を出す
- エラー:
  - OSError 以外の例外は呼び出し側へそのまま送出する

## `engine/process_launcher.py`

### `engine.process_launcher.LaunchedProcess.consume_engine_stop`

- 種類: method
- シグネチャ: `def consume_engine_stop(self) -> bool`
- 場所: `engine/process_launcher.py:80`
- 責務: このプロセスがエンジンの再起動・停止で止められたかを返し、記録を消す
- 処理: pidの停止記録を1回だけ取り出す
- 引数: {}
- 戻り値: エンジンが止めたならTrue、勝手に終了したならFalse（bool）
- 副作用: 停止記録を削除する

### `engine.process_launcher.mark_intentional_stop`

- 種類: function
- シグネチャ: `def mark_intentional_stop(pid: int) -> None`
- 場所: `engine/process_launcher.py:28`
- 責務: エンジンが意図的に止めるプロセスのpidを記録する
- 処理: ロック内で _INTENTIONAL_STOPS に pid を入れる
- 引数:
  - pid: エンジンが止めるプロセスのID
- 戻り値: []
- 副作用: モジュール内の停止記録を1件増やす

### `engine.process_launcher.consume_intentional_stop`

- 種類: function
- シグネチャ: `def consume_intentional_stop(pid: int) -> bool`
- 場所: `engine/process_launcher.py:41`
- 責務: 指定PIDの意図的な停止の記録を1回だけ取り出し、記録を消す
- 処理: ロック内で pid の記録を探し、あれば消してTrueを返す
- 引数:
  - pid: 終了したプロセスのID
- 戻り値: 意図的な停止ならTrue、勝手に終了したならFalse（bool）
- 副作用: 記録があれば削除する

### `engine.process_launcher.forget_intentional_stop`

- 種類: function
- シグネチャ: `def forget_intentional_stop(pid: int) -> None`
- 場所: `engine/process_launcher.py:57`
- 責務: 新しく起動したpidに残っている古い停止記録を消す（pidの再利用で誤判定しないため）
- 処理: ロック内で pid の記録があれば消す
- 引数:
  - pid: 新しく起動したプロセスのID
- 戻り値: []
- 副作用: 古い停止記録を削除する

## `engine/project_creator.py`

### `engine.project_creator.ProjectCreator.create_project`

- 種類: method
- シグネチャ: `def create_project(self, parent: Path, name: str, template_id: str=DEFAULT_TEMPLATE_ID) -> Path`
- 場所: `engine/project_creator.py:166`
- 責務: create_project: テンプレートをコピーし、プロジェクト名を埋めて新規プロジェクトを作る
- 処理:
  - 1: テンプレートを検証し、作成先が未使用か確認する
  - 2: files を丸ごとコピーし、directories を用意する
  - 3: text_files の {{name}} をプロジェクト名に置換する（JSONは文字列として安全にする）
  - 4: 作成直後に診断（マニフェストと内容の検証）を行い、エラーがあれば作ったフォルダーを消して失敗させる
- 引数:
  - parent: 作成先の親フォルダー
  - name: プロジェクト名
  - template_id: 使うテンプレートID
- 戻り値:
  - manifest_path: 作成した engine_project.json のパス
- 副作用:
  - parent 配下にプロジェクトのフォルダーとファイルを作る
- エラー:
  - FileExistsError: 同名のプロジェクトがあるとき
  - TemplateError: テンプレートが不正・不明なとき

### `engine.project_creator.load_template`

- 種類: function
- シグネチャ: `def load_template(template_root: Path) -> ProjectTemplate`
- 場所: `engine/project_creator.py:71`
- 責務: load_template: template.json を検証して ProjectTemplate に変換する
- 処理:
  - 1: JSONを読み込む
  - 2: schema_version・必須項目・IDとフォルダー名の一致・files の存在を検証する
- 引数:
  - template_root: テンプレートのフォルダー
- 戻り値:
  - template: 検証済みのテンプレート
- エラー:
  - TemplateError: 定義が不正なとき

## `engine/project_diagnostics.py`

### `engine.project_diagnostics.diagnose_project`

- 種類: function
- シグネチャ: `def diagnose_project(manifest_path: Path) -> list[Diagnostic]`
- 場所: `engine/project_diagnostics.py:79`
- 責務: diagnose_project: マニフェストから、部屋・キャラクター・イベント・配置物・会話と、その間の参照を診断する
- 処理:
  - 1: マニフェストを読む。読めなければ、以降は診断できないので1件だけ返す
  - 2: ゲームの起動と同じ順に、部屋・イベント・配置物・キャラクターを読む（読めなければerror）
  - 3: 読込時に黙って捨てられる配置・会話をwarningにする
  - 4: イベントの必要タグが配置物にあるか、会話が使うタグが配置物にあるかを確認する
- 引数:
  - manifest_path: engine_project.json のパス
- 戻り値:
  - diagnostics: 診断の一覧。問題がなければ空
- 副作用:
  - なし（ファイルを書き換えない）

### `engine.project_diagnostics.summarize`

- 種類: function
- シグネチャ: `def summarize(diagnostics: list[Diagnostic]) -> dict[str, int]`
- 場所: `engine/project_diagnostics.py:194`
- 責務: summarize: 診断の件数を重大度ごとに数える
- 引数:
  - diagnostics: 診断の一覧
- 戻り値:
  - counts: 重大度 → 件数

## `engine/template_dialog.py`

### `engine.template_dialog.choose_template`

- 種類: function
- シグネチャ: `def choose_template(parent: tk.Misc, templates: Sequence[ProjectTemplate], default_id: str, *, project_name: str='', destination: Path | None=None) -> str | None`
- 場所: `engine/template_dialog.py:37`
- 責務: choose_template: テンプレートを選ばせ、作成直前に作成先・プロジェクト名・テンプレート名を確認させて、選んだテンプレートのIDを返す
- 処理:
  - 1: 選択欄（名前）と説明ラベルを持つモーダルウィンドウを開く（選択画面）
  - 2: 選択を変えると説明を更新する
  - 3: 選択画面の「作成」で確認画面へ進む。確認画面は作成先の完全なパス・プロジェクト名・テンプレート名を表示する
  - 4: 確認画面の「作成」でID、「戻る」で選択画面へ戻る（選んでいたテンプレートは保持する）
  - 5: 選択画面の「キャンセル」または閉じるで None を返す
- 引数:
  - parent: 親ウィンドウ
  - templates: 選べるテンプレート（1件以上）
  - default_id: 最初に選んでおくテンプレートID
  - project_name: 作成するプロジェクト名（確認画面に表示する。未指定は空文字）
  - destination: 作成先の親フォルダー（確認画面で 親フォルダー/プロジェクト名 の完全なパスとして表示する。未指定は None）
- 戻り値:
  - template_id: 確認画面で「作成」を押した時のテンプレートID。キャンセル時は None
- 副作用:
  - モーダルウィンドウを表示し、閉じるまで待つ。ウィンドウの中身は画面ごとに作り直す

### `engine.template_dialog.describe_destination`

- 種類: function
- シグネチャ: `def describe_destination(project_name: str, destination: Path | None) -> str`
- 場所: `engine/template_dialog.py:140`
- 責務: describe_destination: 作成されるプロジェクトフォルダーの完全なパスを確認画面用の文字に直す
- 処理:
  - 1: 作成先またはプロジェクト名が未指定なら「（未指定）」を返す
  - 2: ProjectCreator と同じ規則でプロジェクト名を整え、作成先の絶対パスと連結する
  - 3: 名前が整えられない（空になる）場合は「プロジェクト名が不正です」を返す
- 引数:
  - project_name: プロジェクト名
  - destination: 作成先の親フォルダー（None は未指定）
- 戻り値:
  - text: 確認画面に表示する文字
- エラー:
  - なし（不正な名前は文字で伝え、例外にしない）

## `engine/ui_theme.py`

### `engine.ui_theme.apply`

- 種類: function
- シグネチャ: `def apply(root: tk.Misc) -> ttk.Style`
- 場所: `engine/ui_theme.py:47`
- 責務: ルートと以後に作る部品へ暗い配色を適用する
- 処理: rootの背景色を設定し、Tkの既定値とttkのクラス別スタイルを組み立てる
- 引数:
  - root: 配色を適用する親ウィジェット
- 戻り値: 適用に使ったttk.Style

## コメントが無い・JSONが壊れている公開宣言

| 場所 | 宣言 | 状態 |
| --- | --- | --- |
| `engine/character_repository.py:10` | `engine.character_repository.CharacterRepository` | コメントが無い |
| `engine/character_repository.py:26` | `engine.character_repository.CharacterRepository.load` | コメントが無い |
| `engine/character_repository.py:44` | `engine.character_repository.CharacterRepository.save` | コメントが無い |
| `engine/character_repository.py:92` | `engine.character_repository.CharacterRepository.validate` | コメントが無い |
| `engine/conversation_definition.py:7` | `engine.conversation_definition.ConversationDefinition` | コメントが無い |
| `engine/conversation_repository.py:11` | `engine.conversation_repository.ConversationRepository` | コメントが無い |
| `engine/conversation_repository.py:26` | `engine.conversation_repository.ConversationRepository.load` | コメントが無い |
| `engine/conversation_repository.py:40` | `engine.conversation_repository.ConversationRepository.load_problems` | コメントが無い |
| `engine/conversation_repository.py:62` | `engine.conversation_repository.ConversationRepository.load_editable` | コメントが無い |
| `engine/conversation_repository.py:65` | `engine.conversation_repository.ConversationRepository.save_editable` | コメントが無い |
| `engine/evaluation_logger.py:8` | `engine.evaluation_logger.EvaluationLogger` | コメントが無い |
| `engine/evaluation_logger.py:19` | `engine.evaluation_logger.EvaluationLogger.log_frame` | コメントが無い |
| `engine/evaluation_logger.py:37` | `engine.evaluation_logger.EvaluationLogger.close` | コメントが無い |
| `engine/event_definition.py:7` | `engine.event_definition.EventDefinition` | コメントが無い |
| `engine/event_repository.py:10` | `engine.event_repository.EventRepository` | コメントが無い |
| `engine/event_repository.py:16` | `engine.event_repository.EventRepository.load` | コメントが無い |
| `engine/event_repository.py:65` | `engine.event_repository.EventRepository.validate_required_tags` | コメントが無い |
| `engine/godot_runner.py:25` | `engine.godot_runner.GodotInvocation` | コメントが無い |
| `engine/godot_runner.py:32` | `engine.godot_runner.resolve_godot` | コメントが無い |
| `engine/godot_runner.py:81` | `engine.godot_runner.prepare_godot_invocation` | コメントが無い |
| `engine/godot_runner.py:204` | `engine.godot_runner.run_godot` | コメントが無い |
| `engine/main_window.py:30` | `engine.main_window.MainWindow` | コメントが無い |
| `engine/main_window.py:521` | `engine.main_window.MainWindow.open_project` | コメントが無い |
| `engine/manifest_loader.py:10` | `engine.manifest_loader.resolve_project_path` | コメントが無い |
| `engine/manifest_loader.py:101` | `engine.manifest_loader.load_content_paths` | コメントが無い |
| `engine/manifest_loader.py:114` | `engine.manifest_loader.load_content_manifest` | コメントが無い |
| `engine/manifest_loader.py:131` | `engine.manifest_loader.load_project_type` | コメントが無い |
| `engine/manifest_loader.py:143` | `engine.manifest_loader.load_project_manifest` | コメントが無い |
| `engine/pixel_object_repository.py:17` | `engine.pixel_object_repository.PixelObjectRepository` | コメントが無い |
| `engine/pixel_object_repository.py:33` | `engine.pixel_object_repository.PixelObjectRepository.paths_for` | コメントが無い |
| `engine/pixel_object_repository.py:40` | `engine.pixel_object_repository.PixelObjectRepository.save` | コメントが無い |
| `engine/pixel_object_repository.py:68` | `engine.pixel_object_repository.PixelObjectRepository.load` | コメントが無い |
| `engine/pixel_object_repository.py:79` | `engine.pixel_object_repository.PixelObjectRepository.image_from_pixels` | コメントが無い |
| `engine/pixel_object_repository.py:110` | `engine.pixel_object_repository.PixelObjectRepository.library_images` | コメントが無い |
| `engine/pixel_object_repository.py:120` | `engine.pixel_object_repository.PixelObjectRepository.source_for_image` | コメントが無い |
| `engine/pixel_object_repository.py:11` | `engine.pixel_object_repository.safe_object_stem` | コメントが無い |
| `engine/placement_definition.py:8` | `engine.placement_definition.PlacementDefinition` | コメントが無い |
| `engine/placement_repository.py:16` | `engine.placement_repository.PlacementRepository` | コメントが無い |
| `engine/placement_repository.py:32` | `engine.placement_repository.PlacementRepository.load` | コメントが無い |
| `engine/placement_repository.py:57` | `engine.placement_repository.PlacementRepository.load_problems` | コメントが無い |
| `engine/placement_repository.py:91` | `engine.placement_repository.PlacementRepository.load_editable` | コメントが無い |
| `engine/placement_repository.py:94` | `engine.placement_repository.PlacementRepository.save_editable` | コメントが無い |
| `engine/placement_repository.py:108` | `engine.placement_repository.PlacementRepository.tags` | コメントが無い |
| `engine/placement_repository.py:11` | `engine.placement_repository.normalize_tag` | コメントが無い |
| `engine/playtest.py:29` | `engine.playtest.PlaytestResult` | コメントが無い |
| `engine/playtest.py:257` | `engine.playtest.PlaytestService` | コメントが無い |
| `engine/playtest_ui.py:193` | `engine.playtest_ui.PlaytestLauncher` | 書式が壊れている: 項目の形が分からない: } |
| `engine/process_launcher.py:64` | `engine.process_launcher.LaunchedProcess` | コメントが無い |
| `engine/process_launcher.py:70` | `engine.process_launcher.LaunchedProcess.poll` | コメントが無い |
| `engine/process_launcher.py:83` | `engine.process_launcher.LaunchedProcess.log_tail` | コメントが無い |
| `engine/process_launcher.py:92` | `engine.process_launcher.ProcessLauncher` | コメントが無い |
| `engine/process_launcher.py:99` | `engine.process_launcher.ProcessLauncher.launch_game` | コメントが無い |
| `engine/process_launcher.py:102` | `engine.process_launcher.ProcessLauncher.launch_editor` | コメントが無い |
| `engine/process_launcher.py:105` | `engine.process_launcher.ProcessLauncher.launch_godot` | コメントが無い |
| `engine/process_launcher.py:131` | `engine.process_launcher.ProcessLauncher.prepare_godot_async` | コメントが無い |
| `engine/process_launcher.py:154` | `engine.process_launcher.ProcessLauncher.launch_prepared_godot` | コメントが無い |
| `engine/project_creator.py:21` | `engine.project_creator.TemplateError` | コメントが無い |
| `engine/project_creator.py:26` | `engine.project_creator.ProjectTemplate` | コメントが無い |
| `engine/project_creator.py:110` | `engine.project_creator.ProjectCreator` | コメントが無い |
| `engine/project_creator.py:125` | `engine.project_creator.ProjectCreator.list_templates` | コメントが無い |
| `engine/project_creator.py:134` | `engine.project_creator.ProjectCreator.get_template` | コメントが無い |
| `engine/project_diagnostics.py:31` | `engine.project_diagnostics.Diagnostic` | コメントが無い |
| `engine/project_diagnostics.py:200` | `engine.project_diagnostics.to_json` | コメントが無い |
| `engine/project_manifest.py:10` | `engine.project_manifest.ProjectManifest` | コメントが無い |
| `engine/project_manifest.py:22` | `engine.project_manifest.ProjectManifest.editor` | コメントが無い |
| `engine/room_definition.py:11` | `engine.room_definition.RoomDefinition` | コメントが無い |
| `engine/room_renderer.py:8` | `engine.room_renderer.RoomRenderer` | コメントが無い |
| `engine/room_renderer.py:14` | `engine.room_renderer.RoomRenderer.render` | コメントが無い |
| `engine/room_repository.py:10` | `engine.room_repository.RoomRepository` | コメントが無い |
| `engine/room_repository.py:16` | `engine.room_repository.RoomRepository.load` | コメントが無い |
| `engine/scroll_frame.py:20` | `engine.scroll_frame.ScrollFrame` | コメントが無い |
| `engine/scroll_frame.py:43` | `engine.scroll_frame.ScrollFrame.scrollbar_visible` | コメントが無い |
| `engine/scroll_frame.py:47` | `engine.scroll_frame.ScrollFrame.hscrollbar_visible` | コメントが無い |
| `engine/ui_theme.py:167` | `engine.ui_theme.readable_text` | コメントが無い |
| `engine/ui_theme.py:184` | `engine.ui_theme.contrast_ratio` | コメントが無い |
| `engine/ui_theme.py:192` | `engine.ui_theme.relative_luminance` | コメントが無い |

