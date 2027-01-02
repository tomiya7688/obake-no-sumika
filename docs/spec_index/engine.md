# engine の仕様索引

このファイルは `tools/spec/generate_spec_index.py` が生成する。直接編集せず、宣言の直前のJSON風コメントを直してから再生成する。

対象: `engine/` の公開するクラス・メソッド・関数。コードは import せず、ASTと行の読み取りだけで集めている。

## `engine/atomic_write.py`

### `engine.atomic_write.write_text_atomic`

- 種類: function
- シグネチャ: `def write_text_atomic(path: Path, text: str, encoding: str='utf-8') -> None`
- 場所: `engine/atomic_write.py:41`
- 責務: write_text_atomic: テキストを同じフォルダーの一時ファイルに書き、置き換えで保存先へ差し替える
- 処理:
  - 1: 保存先と同じフォルダーに、名前の重ならない一時ファイルを作る
  - 2: 一時ファイルへ text を書く（改行・エンコードは Path.write_text と同じ）
  - 3: 保存先が既にあれば権限を引き継ぎ、os.replace で差し替える。
  - PermissionError（Windowsで別の処理が開いている時など）だけは20ms間隔で最大0.5秒再試行する
  - 4: 途中で失敗したら一時ファイルを消して例外をそのまま送出する
- 引数:
  - path: 保存先のファイル
  - text: 書き込む内容
  - encoding: 文字コード（既定はUTF-8）
- 戻り値: []
- 副作用:
  - 保存先を差し替える。一時ファイルを1つ作り、成功・失敗のどちらでも残さない
- エラー:
  - OSError などの書き込み・置き換えの失敗は、そのまま送出する。
  - PermissionError は再試行の時間内に成功しなければ送出し、元のファイルは残る

### `engine.atomic_write.replace_with_retry`

- 種類: function
- シグネチャ: `def replace_with_retry(source: Path, target: Path) -> None`
- 場所: `engine/atomic_write.py:71`
- 責務: replace_with_retry: 保存先が一時的に開かれていても置き換えられるようにする
- 処理:
  - 1: os.replace を試し、PermissionError なら短く待って再試行する
  - 2: 期限を過ぎたら最後の PermissionError を送出する。他の例外は再試行しない
- 引数:
  - source: 差し替えに使う一時ファイル
  - target: 保存先のファイル
- 戻り値: []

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

## `engine/character_repository.py`

### `engine.character_repository.CharacterRepository`

- 種類: class
- シグネチャ: `class CharacterRepository`
- 場所: `engine/character_repository.py:21`
- 責務: CharacterRepository: プロジェクト内のキャラクター定義を読み込み、検証して保存する
- フィールド:
  - project_root: プロジェクトのルート（解決済み）
  - data_path: キャラクターJSONの場所（プロジェクト内に限る）
  - room_width: 部屋の幅（始点の範囲に使う）
  - room_height: 部屋の高さ（始点の範囲に使う）

### `engine.character_repository.CharacterRepository.load`

- 種類: method
- シグネチャ: `def load(self) -> tuple[CharacterDefinition, ...]`
- 場所: `engine/character_repository.py:51`
- 責務: load: キャラクター定義の一覧をJSONから読み、検証して返す
- 処理:
  - 1: schema_version が1か、characters が空でない一覧かを確かめる
  - 2: 各要素を _parse で定義にする
  - 3: id の重複は ValueError にする
- 引数: []
- 戻り値:
  - definitions: 検証済みのキャラクター定義（順序を保持）

### `engine.character_repository.CharacterRepository.save`

- 種類: method
- シグネチャ: `def save(self, definitions: list[CharacterDefinition]) -> None`
- 場所: `engine/character_repository.py:83`
- 責務: save: キャラクター定義の一覧を検証し、JSONへ原子的に保存する
- 処理:
  - 1: 空でないことと id の重複を確かめる
  - 2: 各定義を validate で確かめ、保存形式にする
  - 3: write_text_atomic で保存先を置き換える
- 引数:
  - definitions: 保存するキャラクター定義の一覧
- 戻り値: []

### `engine.character_repository.CharacterRepository.validate`

- 種類: method
- シグネチャ: `def validate(self, definition: CharacterDefinition) -> None`
- 場所: `engine/character_repository.py:145`
- 責務: validate: 編集された1件のキャラクター定義が保存できる値か確かめる（書き込みはしない）
- 処理:
  - 1: id・表示名が空でなく、画像がプロジェクト内に実在するか確かめる
  - 2: 始点・表示高さ・性格・向き・吹き出し位置・行動の重みを範囲内か確かめる
  - 3: carry_style が hands か mouth か確かめる
- 引数:
  - definition: 確かめるキャラクター定義
- 戻り値: []

## `engine/conversation_definition.py`

### `engine.conversation_definition.ConversationDefinition`

- 種類: class
- シグネチャ: `class ConversationDefinition`
- 場所: `engine/conversation_definition.py:16`
- 責務: ConversationDefinition: 会話1件（重みつきの段階の列）を表す
- フィールド:
  - weight: 選ばれやすさの重み
  - steps: 段階の列（say・move・take・put・eat・event のいずれか）

## `engine/conversation_repository.py`

### `engine.conversation_repository.ConversationRepository`

- 種類: class
- シグネチャ: `class ConversationRepository`
- 場所: `engine/conversation_repository.py:22`
- 責務: ConversationRepository: 会話デッキを正規化して読み、原子的に保存する
- フィールド:
  - data_path: 会話JSONの場所
  - speaker_ids: 有効な話者IDの一覧
  - actor_ids: 有効な行為者IDの一覧
  - event_ids: 有効なイベントIDの一覧

### `engine.conversation_repository.ConversationRepository.load`

- 種類: method
- シグネチャ: `def load(self) -> tuple[ConversationDefinition, ...]`
- 場所: `engine/conversation_repository.py:51`
- 責務: load: 会話の一覧をJSONから読み、正規化して返す（壊れた項目は黙って捨てる寛容な読み込み）
- 処理:
  - 1: 読めない、または配列でなければ空を返す
  - 2: 各項目を寛容な規則で _parse_entry にかける
  - 3: 正規化できない項目は捨てる
- 引数: []
- 戻り値:
  - conversations: 正規化済みの会話定義（順序を保持）

### `engine.conversation_repository.ConversationRepository.load_problems`

- 種類: method
- シグネチャ: `def load_problems(self) -> list[str]`
- 場所: `engine/conversation_repository.py:78`
- 責務: load_problems: load が黙って捨てる内容を、厳格な規則で一覧にする（診断用）
- 処理:
  - 1: ファイルの読込・JSON・最上位が配列かを確かめる
  - 2: 各項目を厳格に検証し、失敗理由を会話番号つきで集める
- 引数: []
- 戻り値:
  - problems: 問題の説明の一覧（問題が無ければ空）

### `engine.conversation_repository.ConversationRepository.load_editable`

- 種類: method
- シグネチャ: `def load_editable(self) -> list[dict[str, object]]`
- 場所: `engine/conversation_repository.py:113`
- 責務: load_editable: 編集画面用に、正規化した会話を保存形式の辞書の一覧にする
- 処理:
  - 1: load で会話を読む
  - 2: 各会話を保存形式の辞書にする
- 引数: []
- 戻り値:
  - editable: 保存形式の辞書の一覧

### `engine.conversation_repository.ConversationRepository.save_editable`

- 種類: method
- シグネチャ: `def save_editable(self, editable: list[dict[str, object]]) -> None`
- 場所: `engine/conversation_repository.py:130`
- 責務: save_editable: 編集画面の会話を厳格に検証し、原子的に保存する
- 処理:
  - 1: 空でないことを確かめる
  - 2: 各項目を厳格に検証する（不正なら保存しない）
  - 3: 保存形式のJSONを write_text_atomic で書く
- 引数:
  - editable: 編集画面の会話の辞書の一覧
- 戻り値: []

### `engine.conversation_repository.ConversationRepository.normalize_step`

- 種類: method
- シグネチャ: `def normalize_step(self, raw: object) -> dict[str, str] | None`
- 場所: `engine/conversation_repository.py:148`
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

## `engine/evaluation_logger.py`

### `engine.evaluation_logger.EvaluationLogger`

- 種類: class
- シグネチャ: `class EvaluationLogger`
- 場所: `engine/evaluation_logger.py:18`
- 責務: EvaluationLogger: 開発時の挙動確認のため、フレームごとの状態をJSONL形式で書く
- フィールド:
  - path: 出力先のファイル
  - sample_interval: 何フレームごとに書くか（1以上）
  - file: 開いている出力ファイル

### `engine.evaluation_logger.EvaluationLogger.log_frame`

- 種類: method
- シグネチャ: `def log_frame(self, frame: int, elapsed: float, ghosts: Iterable[object], objects: Iterable[object]) -> None`
- 場所: `engine/evaluation_logger.py:46`
- 責務: log_frame: 1フレーム分の幽霊と配置物の状態を、1行のJSONとして書く
- 処理:
  - 1: sample_interval に合わないフレームは書かない
  - 2: 幽霊と配置物を保存用の辞書にする
  - 3: 1行のJSONとして書き、すぐ flush する
- 引数:
  - frame: フレーム番号
  - elapsed: 経過秒
  - ghosts: 幽霊の一覧
  - objects: 配置物の一覧
- 戻り値: []

### `engine.evaluation_logger.EvaluationLogger.close`

- 種類: method
- シグネチャ: `def close(self) -> None`
- 場所: `engine/evaluation_logger.py:74`
- 責務: close: 出力ファイルを閉じる
- 処理:
  - 1: file を close する
- 引数: []
- 戻り値: []

## `engine/event_definition.py`

### `engine.event_definition.EventDefinition`

- 種類: class
- シグネチャ: `class EventDefinition`
- 場所: `engine/event_definition.py:18`
- 責務: EventDefinition: 会話から選べるイベント1件の情報を表す
- フィールド:
  - id: イベントID
  - label: 表示名
  - terminal: true なら、このイベントで会話を終える
  - required_tag: このイベントに必要な配置物のタグ（不要なら None）

## `engine/event_repository.py`

### `engine.event_repository.EventRepository`

- 種類: class
- シグネチャ: `class EventRepository`
- 場所: `engine/event_repository.py:18`
- 責務: EventRepository: ゲームツールで共有するイベント一覧を読み、検証する
- フィールド:
  - data_path: イベントJSONの場所

### `engine.event_repository.EventRepository.load`

- 種類: method
- シグネチャ: `def load(self) -> tuple[EventDefinition, ...]`
- 場所: `engine/event_repository.py:38`
- 責務: load: イベント一覧をJSONから読み、検証して返す
- 処理:
  - 1: schema_version が整数の1か、events が空でない一覧かを確かめる
  - 2: 各イベントの id・label・required_tag・terminal を検証する（重複IDは拒否）
  - 3: required_tag を配置物のタグと同じ規則で正規化して定義にする
- 引数: []
- 戻り値:
  - events: 検証済みのイベント定義（順序を保持）

### `engine.event_repository.EventRepository.validate_required_tags`

- 種類: method
- シグネチャ: `def validate_required_tags(events: tuple[EventDefinition, ...], available_tags: list[str]) -> None`
- 場所: `engine/event_repository.py:102`
- 責務: validate_required_tags: 必要なタグがすべて配置物にあるかを確かめる
- 処理:
  - 1: 配置物のタグを集合にする
  - 2: 必要なタグのうち配置物にないものを集める
  - 3: 1つでもあれば ValueError にする
- 引数:
  - events: イベント定義の一覧
  - available_tags: 配置物のタグの一覧
- 戻り値: []

## `engine/file_lock.py`

### `engine.file_lock.exclusive_lock`

- 種類: function
- シグネチャ: `def exclusive_lock(path: Path, timeout: float=2.0) -> Iterator[None]`
- 場所: `engine/file_lock.py:92`
- 責務: 設定ファイルを書く間、ほかのエンジンが同時に書かないように排他ロックを取る
- 処理:
  - 1: settings.json の隣の settings.json.lock を開く（無ければ作る）
  - 2: ロックを取る。取れなければ 20ms 間隔で再試行し、timeout を過ぎたら日本語の理由の OSError にする
  - 3: 呼び出し側の処理を実行する。終了時（例外でも）にロックを解放して閉じる
  - 4: ロックファイルは消さない。消すと、古いファイルをロックしているプロセスと新しいファイルをロックするプロセスが同時に入れてしまうため
- 引数:
  - path: 保護する設定ファイルのパス（ロックはその隣の .lock に掛ける）
  - timeout: ロックを待つ秒数（既定 2.0 秒）
- 戻り値: with の中で何も返さない（コンテキストマネージャー）
- 副作用: ロックファイルを作る。ロックを持つ間、ほかのプロセスの保存を待たせる
- エラー:
  - OSError: 時間内にロックが取れない時（「ほかのエンジンが設定を保存中です」）
  - OSError: ロックファイルを開けない等、ロック以外の失敗（そのまま送出する）

## `engine/godot_runner.py`

### `engine.godot_runner.GodotInvocation`

- 種類: class
- シグネチャ: `class GodotInvocation`
- 場所: `engine/godot_runner.py:70`
- 責務: GodotInvocation: 検証済みで変更できない起動引数と、起動時に選んでいたプロジェクトの定義を持つ
- フィールド:
  - command: Godotへ渡す実行ファイルと引数の並び
  - manifest: 起動時に選んでいたプロジェクトの定義

### `engine.godot_runner.supports_godot_runtime`

- 種類: function
- シグネチャ: `def supports_godot_runtime(manifest: ProjectManifest) -> bool`
- 場所: `engine/godot_runner.py:38`
- 責務: 現行のGodotランタイムで実行できるプロジェクト構成かどうかを判定する
- 処理:
  - 1: project_type が standard か確認する
  - 2: characters のUTF-8 JSONを読み、IDの前後をGodotと同じ方法で整えて kadoka と maru の2体ちょうどか確認する
- 引数:
  - manifest: 判定対象のプロジェクト定義
- 戻り値:
  - supported: Godot版で起動できる構成なら True

### `engine.godot_runner.describe_missing_godot`

- 種類: function
- シグネチャ: `def describe_missing_godot(exc: GodotNotFoundError) -> str`
- 場所: `engine/godot_runner.py:135`
- 責務: 見つからなかった Godot を、作業画面・エディターに出す日本語の文にする（英語の例外文を画面に出さない）
- 処理:
  - 1: kind で分ける。auto は「Godot の場所」の「変更」での指定を、env は GODOT_BIN が指すファイルが無いことを、settings は利用者設定のパスと「自動検出に戻す」を示す
  - 2: それ以外の種類は例外の文（str(exc)）をそのまま返す
- 引数:
  - exc: choose_godot などが投げた GodotNotFoundError
- 戻り値: 画面に出す日本語の文

### `engine.godot_runner.resolve_godot`

- 種類: function
- シグネチャ: `def resolve_godot(executable: Path | None=None, *, use_user_settings: bool=True) -> Path`
- 場所: `engine/godot_runner.py:195`
- 責務: resolve_godot: 使うGodot実行ファイルのパスを決める（choose_godot の結果のパスだけを返す）
- 処理:
  - 1: choose_godot に渡して、根拠は捨てる
- 引数:
  - executable: 指定するGodot実行ファイル（省略可）
  - use_user_settings: 利用者設定を見るか（既定は見る）
- 戻り値:
  - path: 解決済みのGodot実行ファイルのパス
- エラー:
  - ValueError: GODOT_BIN が空の場合
  - FileNotFoundError: 指定・設定・検出したファイルが無い場合

### `engine.godot_runner.verify_godot`

- 種類: function
- シグネチャ: `def verify_godot(executable: Path) -> None`
- 場所: `engine/godot_runner.py:236`
- 責務: Godot 4の実行ファイルを起動前に検査し、非対応や失敗なら例外にする
- 処理: --version を10秒以内に実行し、終了コードと版番号の形式を確かめる。Windowsだけコンソール窓を出さない
- 引数:
  - executable: 検査するGodot実行ファイルのパス
- 戻り値: []
- エラー: 起動失敗・タイムアウト・終了コード非0・版番号不一致でRuntimeError

### `engine.godot_runner.prepare_godot_invocation`

- 種類: function
- シグネチャ: `def prepare_godot_invocation(project_path: Path, *, executable: Path | None=None, headless: bool=False, test_frames: int | None=None, seed: int | None=None, expected_manifest: ProjectManifest | None=None, evaluation_log: Path | None=None) -> GodotInvocation`
- 場所: `engine/godot_runner.py:287`
- 責務: prepare_godot_invocation: Godotプレイテストの起動引数を、プロジェクトの検証を通してから組み立てる（ゲームは起動しない）
- 処理:
  - 1: engine_project.json の標準プロジェクトかを確かめ、マニフェストを読む
  - 2: フレーム数・種・評価ログの指定を検証する
  - 3: Godot を解決して verify_godot で確かめ、起動引数を組み立てる
- 引数:
  - project_path: engine_project.json のパス
  - executable: Godotの実行ファイル（省略可）
  - headless: 画面なしで実行するか
  - test_frames: 終了するフレーム数（省略可）
  - seed: 乱数の種（省略可）
  - expected_manifest: 画面で選択中の定義（違えば ValueError）
  - evaluation_log: 評価ログの出力先（省略可）
- 戻り値:
  - invocation: 起動引数と定義を持つ GodotInvocation
- エラー:
  - ValueError: 指定や定義が不正な場合
  - FileNotFoundError: ランタイムや Godot が無い場合

### `engine.godot_runner.prepare_godot_invocation_async`

- 種類: function
- シグネチャ: `def prepare_godot_invocation_async(project_path: Path, *, executable: Path | None=None, headless: bool=False, test_frames: int | None=None, seed: int | None=None, expected_manifest: ProjectManifest | None=None, evaluation_log: Path | None=None) -> Future[GodotInvocation]`
- 場所: `engine/godot_runner.py:363`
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

### `engine.godot_runner.run_godot`

- 種類: function
- シグネチャ: `def run_godot(project_path: Path, *, executable: Path | None=None, headless: bool=False, test_frames: int | None=None, seed: int | None=None, evaluation_log: Path | None=None) -> int`
- 場所: `engine/godot_runner.py:435`
- 責務: run_godot: Godotを起動し、終了まで待って終了コードを返す
- 処理:
  - 1: prepare_godot_invocation で検証と引数の組み立てを行う
  - 2: プロジェクトのフォルダーを作業ディレクトリにして起動し、終了を待つ
  - 3: 終了コードを返す
- 引数:
  - project_path: engine_project.json のパス
  - executable: Godotの実行ファイル（省略可）
  - headless: 画面なしで実行するか
  - test_frames: 終了するフレーム数（省略可）
  - seed: 乱数の種（省略可）
  - evaluation_log: 評価ログの出力先（省略可）
- 戻り値:
  - returncode: Godotの終了コード

## `engine/home_view.py`

### `engine.home_view.LoadFailure`

- 種類: class
- シグネチャ: `class LoadFailure`
- 場所: `engine/home_view.py:30`
- 責務: 直近に読めなかった定義の、指定した絶対パスとエラーの文を持つ
- フィールド:
  - path: 指定した定義ファイルの絶対パス
  - message: エラーの文（日本語）

### `engine.home_view.RecentEntry`

- 種類: class
- シグネチャ: `class RecentEntry`
- 場所: `engine/home_view.py:47`
- 責務: 最近のプロジェクトの1行を表す
- フィールド:
  - path: 定義ファイルの絶対パス
  - name: 定義から読んだ名前（読めない時は None）
  - is_bundled: 一覧が空の時に出す同梱のプロジェクトかどうか（外すボタンを出さない）
  - exists: 定義ファイルが今あるかどうか（無ければ「見つかりません」、あって読めなければ開いて診断できる）

### `engine.home_view.GodotChoice`

- 種類: class
- シグネチャ: `class GodotChoice`
- 場所: `engine/home_view.py:66`
- 責務: ホームに出す Godot の場所と、その根拠を持つ
- フィールド:
  - path: 使われる実行ファイルのパス（見つからない時は None）
  - source: 選んだ根拠（引数・環境変数 GODOT_BIN・利用者設定・自動検出）。見つからない時は空
  - reason: 見つからない時の理由の文
  - env_override: GODOT_BIN が設定されていて、それが優先されるかどうか

### `engine.home_view.HomeView`

- 種類: class
- シグネチャ: `class HomeView`
- 場所: `engine/home_view.py:112`
- 責務: ホーム画面を描き、開く・新規作成・最近のプロジェクト・Godotの場所・読込失敗の表示と診断を担当する。プロジェクト固有の操作は出さない
- フィールド:
  - root: 親のTkウィンドウ
  - status: 状態表示の変数（作業画面と共有する）
  - project_creator: テンプレートからの作成担当
  - initial_dir: ファイル選択を最初に開くフォルダー（開くたびに呼び出し側が更新する）
  - _open_path: 定義ファイルを開く操作（失敗の表示も受け持つ）
  - _show_created: 作成した定義を読んで作業画面にする操作（失敗は例外で返す）
  - _forget_recent: 最近のプロジェクトから外す操作
  - _set_godot: Godot の場所を指定する操作
  - _reset_godot: Godot の場所を自動検出へ戻す操作

### `engine.home_view.HomeView.show`

- 種類: method
- シグネチャ: `def show(self, failure: LoadFailure | None, recent: tuple[RecentEntry, ...], godot: GodotChoice) -> None`
- 場所: `engine/home_view.py:162`
- 責務: ホームの部品を組み立てる。最近のプロジェクト・Godotの場所・読込の失敗（あれば）を出す
- 処理: 題名と最小サイズを設定し、新規作成・開く・最近のプロジェクト・Godotの場所・失敗の表示・状態表示を置く。全体が画面に入らない時はスクロールできる
- 引数:
  - failure: 直近の読込の失敗（無ければ None）
  - recent: 最近のプロジェクトの一覧（新しい順）
  - godot: 使われる Godot の場所と根拠
- 戻り値: []
- 副作用: 親ウィンドウに部品を追加する。前の画面の部品は呼び出し側が消しておく

### `engine.home_view.describe_load_error`

- 種類: function
- シグネチャ: `def describe_load_error(exc: Exception) -> str`
- 場所: `engine/home_view.py:85`
- 責務: 読込の例外を、利用者に分かる日本語の文にする
- 処理:
  - 1: JSON の解析失敗なら、行と列を付けた文にする
  - 2: 内側に JSON の解析失敗があれば（ファイル名の前置きを残して）その部分だけ置き換える
  - 3: それ以外は例外の文をそのまま使う
- 引数:
  - exc: 読込で起きた OSError または ValueError
- 戻り値: 表示する文字列

## `engine/launch_monitor.py`

### `engine.launch_monitor.LaunchOrigin`

- 種類: class
- シグネチャ: `class LaunchOrigin`
- 場所: `engine/launch_monitor.py:24`
- 責務: 起動した時点の起動元（プロジェクトと対象）を持ち、通知の文に使う表示名を作る
- フィールド:
  - root: 起動元プロジェクトの絶対パス（識別にも使う）
  - name: 起動元のプロジェクト名
  - kind: 起動した対象（ゲーム、エディター名、Godot版、プレイテスト）

### `engine.launch_monitor.LaunchOrigin.label`

- 種類: method
- シグネチャ: `def label(self) -> str`
- 場所: `engine/launch_monitor.py:37`
- 責務: 通知に出す表示名を作る。同じ名前のプロジェクトがあり得るためパスも併記する
- 処理: 対象の後ろに、プロジェクト名とパスを括弧で付ける
- 引数: []
- 戻り値: 表示名

### `engine.launch_monitor.LaunchMonitor`

- 種類: class
- シグネチャ: `class LaunchMonitor`
- 場所: `engine/launch_monitor.py:51`
- 責務: 起動したゲーム・エディター・プレイテストの終了監視と、ワーカーの完了確認の予約を1か所で管理し、画面を閉じる時にまとめて取り消す
- フィールド:
  - root: 親のTkウィンドウ
  - status: 状態表示の変数（終了・異常終了の文言を出す）
  - _launch_poll_ids: 起動の終了確認の予約ID（画面を切り替えても残す）
  - _check_poll_ids: プレイテストの起動・停止の完了確認の予約ID（画面を切り替えても残す）
  - _state_poll_ids: 状態表示の定期確認と、Godot準備の確認の予約ID（作業画面を離れる時に取り消す）

### `engine.launch_monitor.LaunchMonitor.after_launch`

- 種類: method
- シグネチャ: `def after_launch(self, ms: int, callback: Callable[[], None]) -> None`
- 場所: `engine/launch_monitor.py:82`
- 責務: 起動の終了監視に使う予約を1つ作る（予約は起動監視の集合で管理する）
- 処理: root.after で callback を予約し、実行時に予約IDを集合から外してから callback を呼ぶ
- 引数:
  - ms: 待つ時間（ミリ秒）
  - callback: 時間が経った時に呼ぶ関数
- 戻り値: []
- 副作用: root.after で予約を1つ作る

### `engine.launch_monitor.LaunchMonitor.after_state`

- 種類: method
- シグネチャ: `def after_state(self, ms: int, callback: Callable[[], None]) -> None`
- 場所: `engine/launch_monitor.py:95`
- 責務: 作業画面を離れたら取り消す状態確認の予約を1つ作る
- 処理: root.after で callback を予約し、実行時に予約IDを集合から外してから callback を呼ぶ
- 引数:
  - ms: 待つ時間（ミリ秒）
  - callback: 時間が経った時に呼ぶ関数
- 戻り値: []
- 副作用: root.after で予約を1つ作る

### `engine.launch_monitor.LaunchMonitor.after_check`

- 種類: method
- シグネチャ: `def after_check(self, ms: int, callback: Callable[[], None]) -> None`
- 場所: `engine/launch_monitor.py:108`
- 責務: プレイテストの起動・停止の完了確認の予約を1つ作る（作業画面を離れても取り消さない）
- 処理: root.after で callback を予約し、予約IDを完了確認の集合で管理する
- 引数:
  - ms: 待つ時間（ミリ秒）
  - callback: 時間が経った時に呼ぶ関数
- 戻り値: []
- 副作用: root.after で予約を1つ作る

### `engine.launch_monitor.LaunchMonitor.cancel_state_checks`

- 種類: method
- シグネチャ: `def cancel_state_checks(self) -> None`
- 場所: `engine/launch_monitor.py:118`
- 責務: 状態確認の予約だけを取り消す（起動の監視と完了確認は続ける）
- 処理: 状態確認の集合の予約を after_cancel して空にする
- 引数: []
- 戻り値: []
- 副作用: 予約を取り消す

### `engine.launch_monitor.LaunchMonitor.watch_launch`

- 種類: method
- シグネチャ: `def watch_launch(self, origin: LaunchOrigin, launched: LaunchedProcess, *, announced: bool) -> None`
- 場所: `engine/launch_monitor.py:153`
- 責務: 起動したプロセスの終了を、一定間隔で確かめる予約を作る
- 処理: LAUNCH_POLL_MS 後に poll_launch を呼ぶ予約を作る。announced は次の確認へ引き継ぐ
- 引数:
  - origin: 起動した時点の起動元（表示名に使う）
  - launched: 起動したプロセス
  - announced: 実行中の表示を出し済みかどうか
- 戻り値: []
- 副作用: root.after で起動監視の予約を1つ作る

### `engine.launch_monitor.LaunchMonitor.poll_launch`

- 種類: method
- シグネチャ: `def poll_launch(self, origin: LaunchOrigin, launched: LaunchedProcess, *, announced: bool) -> None`
- 場所: `engine/launch_monitor.py:178`
- 責務: 起動したプロセスの終了を確かめ、実行中・正常終了・異常終了の表示を出す
- 処理:
  - 1: まだ動いていれば、初回だけ実行中の表示をして再予約する
  - 2: エンジンが意図的に止めた（再起動・停止）プロセスなら、異常終了の画面を出さず停止の表示にする
  - 3: 正常終了なら終了の表示にする
  - 4: 勝手に異常終了したなら、終了コードとログ末尾を画面に出す
- 引数:
  - origin: 起動した時点の起動元（表示名に使う）
  - launched: 起動したプロセス
  - announced: 実行中の表示を出し済みかどうか
- 戻り値: []
- 副作用: 状態表示を変える。動いている間は次の確認を予約する。異常終了時はエラー画面を出す
- エラー: ログを読めない場合はその旨を画面に出す。例外は送出しない

### `engine.launch_monitor.LaunchMonitor.cancel_on_destroy`

- 種類: method
- シグネチャ: `def cancel_on_destroy(self, event: tk.Event) -> None`
- 場所: `engine/launch_monitor.py:216`
- 責務: エンジンのウィンドウが閉じられた時に、残っている監視の予約をすべて取り消す
- 処理: イベントの発生元が root の時だけ、3つの集合の予約を after_cancel して空にする。子プロセスは止めない
- 引数:
  - event: Destroy のイベント
- 戻り値: []
- 副作用: 予約を取り消す。起動中のゲーム・エディターは止めず、ログは起動元に残る

## `engine/main_window.py`

### `engine.main_window.MainWindow`

- 種類: class
- シグネチャ: `class MainWindow`
- 場所: `engine/main_window.py:55`
- 責務: エンジンの画面（ホームと作業画面）を切り替え、開いているプロジェクト・直近の読込の失敗・利用者設定を保持する
- フィールド:
  - root: 親のTkウィンドウ
  - manifest: 現在開いているプロジェクトの定義（ホームでは None）
  - launcher: プロセス起動の担当（ホームでは None）
  - failure: 直近に読めなかった定義（無ければ None。読込に成功したら消す）
  - project_creator: テンプレートからの作成担当
  - status: 状態表示の変数（ホーム・作業画面・監視が共有する）
  - settings: 利用者設定（最近のプロジェクトと Godot の場所）。保存の失敗時もここには変更を当てる
  - _store: 利用者設定の読み書き担当
  - _pending: 保存に失敗して、まだ保存できていない変更（古い順。次に保存できた時に最新の設定へ当て直す）
  - _pending_base: _pending を当てる前の設定の控え（保留が無い時は None。保存の失敗時だけ入れ、保存できた時に消す）
  - _monitor: 起動の終了監視と予約の取り消し（画面の切替をまたいで持ち続ける）
  - _workspace: 作業画面（1つだけ作り、起動・停止の完了確認を切替をまたいで持つ）
  - _home: ホーム画面

### `engine.main_window.MainWindow.open_project`

- 種類: method
- シグネチャ: `def open_project(self, manifest_path: Path) -> None`
- 場所: `engine/main_window.py:138`
- 責務: 指定した定義を読み込み、その作業画面にして最近のプロジェクトへ入れる
- 処理:
  - 1: load_project_manifest で検証して読む
  - 2: 作業画面に切り替える（準備中のGodot版は取り消す）
  - 3: 最近のプロジェクトへ入れて保存する。保存できなくても開いた状態は変えない
  - 4: 状態表示を開いたプロジェクトのフォルダーにする（保存の失敗があれば併せて出す）
- 引数:
  - manifest_path: 開く定義ファイルのパス
- 戻り値: []
- エラー:
  - OSError: 読めない場合
  - ValueError: 形式が不正な場合（呼び出し側で表示する）

### `engine.main_window.MainWindow.try_open`

- 種類: method
- シグネチャ: `def try_open(self, manifest_path: Path) -> bool`
- 場所: `engine/main_window.py:151`
- 責務: 定義を開き、読めなければホームにパスと理由を出す（起動時・開く・再読込の共通入口）
- 処理: open_project を呼び、OSError と ValueError は日本語の理由にして失敗として保持し、ホームを表示する
- 引数:
  - manifest_path: 開く定義ファイルのパス
- 戻り値: 開けたら True

### `engine.main_window.MainWindow.show_home`

- 種類: method
- シグネチャ: `def show_home(self) -> None`
- 場所: `engine/main_window.py:168`
- 責務: 作業画面を離れてホームを表示する。ほかのエンジンが足した最近のプロジェクトも出す
- 処理: 作業画面の準備と状態確認を取り消し、起動済みの監視と完了確認は残す。設定を読み直してから（保存できていない変更がある時は読み直さない）ホームを作り直す
- 引数: []
- 戻り値: []
- 副作用: 画面の子部品を作り直す。起動したプロセスは止めない

### `engine.main_window.MainWindow.forget_recent`

- 種類: method
- シグネチャ: `def forget_recent(self, path_text: str) -> None`
- 場所: `engine/main_window.py:254`
- 責務: 最近のプロジェクトの一覧から1件を外す
- 処理: 外す変更を最新の設定へ当てて保存し、ホームを出し直す。定義のファイルには触れない
- 引数:
  - path_text: 外す定義ファイルのパスの文字列
- 戻り値: []
- 副作用: 設定ファイルを書く。画面を作り直す

### `engine.main_window.MainWindow.set_godot_path`

- 種類: method
- シグネチャ: `def set_godot_path(self, path: Path) -> None`
- 場所: `engine/main_window.py:266`
- 責務: 利用者が選んだ Godot の実行ファイルを、使う場所として保存する
- 処理: ファイルが無ければ保存せず状態表示に出す。あれば絶対パスを設定として最新の設定へ当てて保存し、ホームを出し直す
- 引数:
  - path: 選ばれた実行ファイル
- 戻り値: []
- 副作用: 設定ファイルを書く。画面を作り直す

### `engine.main_window.MainWindow.reset_godot_path`

- 種類: method
- シグネチャ: `def reset_godot_path(self) -> None`
- 場所: `engine/main_window.py:285`
- 責務: Godot の場所の指定を消し、自動検出へ戻す
- 処理: godot_path を未指定にする変更を最新の設定へ当てて保存し、ホームを出し直す
- 引数: []
- 戻り値: []
- 副作用: 設定ファイルを書く。画面を作り直す

## `engine/manifest_loader.py`

### `engine.manifest_loader.resolve_project_path`

- 種類: function
- シグネチャ: `def resolve_project_path(root: Path, raw_path: object) -> Path`
- 場所: `engine/manifest_loader.py:30`
- 責務: resolve_project_path: マニフェストのパスを絶対パスに直し、プロジェクトの外を拒否する
- 処理:
  - 1: 空でない文字列か確かめる
  - 2: ルートからの絶対パスに解決する
  - 3: ルートの外・存在しないパスは ValueError にする
- 引数:
  - root: プロジェクトのルート
  - raw_path: マニフェストに書かれたパス
- 戻り値:
  - path: 解決済みの絶対パス
- エラー:
  - ValueError: 空・ルートの外・存在しない場合

### `engine.manifest_loader.load_editor_edits`

- 種類: function
- シグネチャ: `def load_editor_edits(raw_edits: object) -> tuple[str, ...]`
- 場所: `engine/manifest_loader.py:62`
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
- 場所: `engine/manifest_loader.py:97`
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

### `engine.manifest_loader.load_content_paths`

- 種類: function
- シグネチャ: `def load_content_paths(root: Path, raw_content: object) -> dict[str, Path]`
- 場所: `engine/manifest_loader.py:138`
- 責務: load_content_paths: 名前つきコンテンツの場所を検証して読む
- 処理:
  - 1: object であることを確かめる
  - 2: 各名前の前後の空白を除き、空なら ValueError にする
  - 3: 各パスを resolve_project_path で解決する
- 引数:
  - root: プロジェクトのルート
  - raw_content: マニフェストの content の値
- 戻り値:
  - content: 名前からパスへの辞書

### `engine.manifest_loader.load_content_manifest`

- 種類: function
- シグネチャ: `def load_content_manifest(root: Path, raw_manifest_path: object) -> tuple[dict[str, Path], Path | None]`
- 場所: `engine/manifest_loader.py:174`
- 責務: load_content_manifest: 任意の外部コンテンツ用マニフェストを読み、その中の content を返す
- 処理:
  - 1: 省略なら空の辞書と None を返す
  - 2: 指定されたファイルを読み、schema_version が1か確かめる
  - 3: content を load_content_paths で検証する
  - 4: 指定したファイルの中の問題は、エラーの文の先頭にそのファイル名を付ける
- 引数:
  - root: プロジェクトのルート
  - raw_manifest_path: content_manifest の値（省略可）
- 戻り値:
  - content: 名前からパスへの辞書
  - manifest_path: 外部マニフェストのパス（無ければ None）
- エラー:
  - ValueError: 形式が不正な場合（外部マニフェストの中の問題はファイル名を含む）
  - OSError: 読めない場合

### `engine.manifest_loader.load_project_type`

- 種類: function
- シグネチャ: `def load_project_type(raw_type: object) -> str`
- 場所: `engine/manifest_loader.py:210`
- 責務: load_project_type: プロジェクトの種類（project_type）を読む。省略時は standard
- 処理:
  - 1: 省略なら standard を返す
  - 2: 前後の空白を除き、空や空白を含む値は ValueError にする
- 引数:
  - raw_type: マニフェストの project_type の値（省略可）
- 戻り値:
  - project_type: 種類の名前

### `engine.manifest_loader.load_runtimes`

- 種類: function
- シグネチャ: `def load_runtimes(raw_runtimes: object, project_type: str) -> tuple[str, ...]`
- 場所: `engine/manifest_loader.py:242`
- 責務: load_runtimes: 省略できる runtimes（選べる実行方式の一覧）を検証して読む
- 処理:
  - 1: 省略（None）なら python だけの一覧を返す
  - 2: 一覧でない・空・文字列でない要素・python と godot 以外の値・重複は読込エラーにする
  - 3: project_type が standard でないのに godot を含む場合は読込エラーにする
- 引数:
  - raw_runtimes: マニフェストの runtimes の値（省略時は None）
  - project_type: 検証済みのプロジェクトの種類
- 戻り値:
  - runtimes: 検証済みの実行方式の一覧（順序を保持し、先頭が既定）
- エラー:
  - ValueError: 値が不正な場合

### `engine.manifest_loader.load_project_manifest`

- 種類: function
- シグネチャ: `def load_project_manifest(manifest_path: Path) -> ProjectManifest`
- 場所: `engine/manifest_loader.py:278`
- 責務: load_project_manifest: engine_project.json を読み、検証して ProjectManifest にまとめる
- 処理:
  - 1: schema_version が1か、名前が空でないか確かめる
  - 2: runtimes・entrypoint・editors・content・content_manifest を各関数で検証する（パスはプロジェクトの内側に限る）
  - 3: 検証済みの内容を ProjectManifest にまとめる
- 引数:
  - manifest_path: engine_project.json のパス
- 戻り値:
  - manifest: 検証済みのプロジェクト定義
- エラー:
  - ValueError: 形式が不正な場合
  - OSError: 読めない場合

## `engine/pixel_object_repository.py`

### `engine.pixel_object_repository.PixelObjectRepository`

- 種類: class
- シグネチャ: `class PixelObjectRepository`
- 場所: `engine/pixel_object_repository.py:46`
- 責務: PixelObjectRepository: 透過PNGの書き出しと、編集用のピクセル元データの保存・読込を担当する
- フィールド:
  - project_root: プロジェクトのルート
  - object_dir: オブジェクト画像の保存先（プロジェクト内に限る）
  - canvas_sizes: 許可するキャンバスの大きさ
  - export_size: 書き出すPNGの大きさ

### `engine.pixel_object_repository.PixelObjectRepository.paths_for`

- 種類: method
- シグネチャ: `def paths_for(self, name: str) -> tuple[Path, Path]`
- 場所: `engine/pixel_object_repository.py:77`
- 責務: paths_for: オブジェクト名から PNG と元データ（.source.json）のパスを決める
- 処理:
  - 1: safe_object_stem で語幹を作る
  - 2: object_dir の中の .png と .source.json のパスにする
- 引数:
  - name: オブジェクトの名前
- 戻り値:
  - paths: (PNGのパス, 元データのパス) の組

### `engine.pixel_object_repository.PixelObjectRepository.save`

- 種類: method
- シグネチャ: `def save(self, name: str, canvas_size: int, pixels: list[list[str | None]]) -> tuple[Path, Path]`
- 場所: `engine/pixel_object_repository.py:102`
- 責務: save: ピクセルの絵を透過PNGと元データとして保存する
- 処理:
  - 1: image_from_pixels で検証して画像にし、書き出しの大きさへ最近傍で拡大縮小する
  - 2: 一時ファイルに PNG と元データを書く
  - 3: 両方を置き換えて保存先にする（起動中の内容の読み直しが開いている瞬間は replace_with_retry で再試行する）
- 引数:
  - name: オブジェクトの名前
  - canvas_size: キャンバスの大きさ
  - pixels: 行ごとの色（#RRGGBB か None）
- 戻り値:
  - paths: (PNGのパス, 元データのパス) の組

### `engine.pixel_object_repository.PixelObjectRepository.load`

- 種類: method
- シグネチャ: `def load(self, source_path: Path) -> tuple[int, list[list[str | None]]]`
- 場所: `engine/pixel_object_repository.py:145`
- 責務: load: 元データ（.source.json）を読み、検証して返す
- 処理:
  - 1: プロジェクト内のパスか、JSONがオブジェクトかを確かめる
  - 2: image_from_pixels で大きさと色を検証する
- 引数:
  - source_path: 元データのパス
- 戻り値:
  - result: (キャンバスの大きさ, 行ごとの色) の組

### `engine.pixel_object_repository.PixelObjectRepository.image_from_pixels`

- 種類: method
- シグネチャ: `def image_from_pixels(self, canvas_size: object, pixels: object) -> Image.Image`
- 場所: `engine/pixel_object_repository.py:173`
- 責務: image_from_pixels: ピクセルの色の並びを RGBA 画像にする（検証を含む）
- 処理:
  - 1: キャンバスの大きさと行・列の数を確かめる
  - 2: None は透明、#RRGGBB は不透明の色にする
  - 3: 形式に合わない色は ValueError にする
- 引数:
  - canvas_size: キャンバスの大きさ
  - pixels: 行ごとの色
- 戻り値:
  - image: RGBA のPIL画像

### `engine.pixel_object_repository.PixelObjectRepository.library_images`

- 種類: method
- シグネチャ: `def library_images(self, extra_images: list[Path]) -> list[Path]`
- 場所: `engine/pixel_object_repository.py:220`
- 責務: library_images: ライブラリに出すPNGの一覧を、保存先と追加分から集める
- 処理:
  - 1: 保存先の .png を集める
  - 2: 追加の画像のうち、プロジェクト内で実在する .png を加える
  - 3: 名前順に並べる
- 引数:
  - extra_images: 追加で出す画像のパス
- 戻り値:
  - images: 重複なしで並んだPNGのパス

### `engine.pixel_object_repository.PixelObjectRepository.source_for_image`

- 種類: method
- シグネチャ: `def source_for_image(self, image_path: Path) -> Path`
- 場所: `engine/pixel_object_repository.py:245`
- 責務: source_for_image: PNG の隣にある元データ（.source.json）のパスを返す
- 処理:
  - 1: プロジェクト内のパスか確かめる
  - 2: 同じ名前で .source.json に変えたパスにする
- 引数:
  - image_path: PNGのパス
- 戻り値:
  - source_path: 元データのパス

### `engine.pixel_object_repository.safe_object_stem`

- 種類: function
- シグネチャ: `def safe_object_stem(name: str) -> str`
- 場所: `engine/pixel_object_repository.py:29`
- 責務: safe_object_stem: オブジェクト名から、読みやすく安全なファイル名の語幹を作る
- 処理:
  - 1: 英数字・かな・漢字・_ と - 以外の並びを _ に置き換える
  - 2: 前後の _ と . を取り除く
  - 3: 空になったら object にする
- 引数:
  - name: オブジェクトの名前
- 戻り値:
  - stem: ファイル名に使える語幹

## `engine/placement_definition.py`

### `engine.placement_definition.PlacementDefinition`

- 種類: class
- シグネチャ: `class PlacementDefinition`
- 場所: `engine/placement_definition.py:24`
- 責務: PlacementDefinition: 部屋の中の配置物1件（検証済み）を表す
- フィールド:
  - id: 配置物のID
  - name: 表示用の名前
  - image: 画像のパス
  - source: 元データのパス（無ければ None）
  - tag: 会話から参照するタグ
  - x: 配置のx座標
  - y: 配置のy座標
  - width: 表示幅
  - visible: 表示するかどうか

## `engine/placement_repository.py`

### `engine.placement_repository.PlacementRepository`

- 種類: class
- シグネチャ: `class PlacementRepository`
- 場所: `engine/placement_repository.py:42`
- 責務: PlacementRepository: 部屋の配置物を読み込み、原子的に保存する
- フィールド:
  - project_root: プロジェクトのルート
  - data_path: 配置物JSONの場所（プロジェクト内に限る）
  - room_width: 部屋の幅（座標の範囲に使う）
  - room_height: 部屋の高さ（座標の範囲に使う）

### `engine.placement_repository.PlacementRepository.load`

- 種類: method
- シグネチャ: `def load(self) -> tuple[PlacementDefinition, ...]`
- 場所: `engine/placement_repository.py:72`
- 責務: load: 配置物の一覧を読み、壊れた項目・重複を捨てて返す（寛容な読み込み）
- 処理:
  - 1: 読めない、または objects が無ければ空を返す
  - 2: 各項目を _parse で検証し、失敗・id重複・タグ重複は捨てる
  - 3: 残りを順序どおり定義にする
- 引数: []
- 戻り値:
  - placements: 検証済みの配置物（順序を保持）

### `engine.placement_repository.PlacementRepository.load_problems`

- 種類: method
- シグネチャ: `def load_problems(self) -> list[str]`
- 場所: `engine/placement_repository.py:110`
- 責務: load_problems: load が捨てる内容を厳格な規則で一覧にする（診断用）
- 処理:
  - 1: 読込・JSON・objects の形を確かめる
  - 2: 各項目を検証し、id とタグの重複と失敗理由を配置番号つきで集める
- 引数: []
- 戻り値:
  - problems: 問題の説明の一覧（問題が無ければ空）

### `engine.placement_repository.PlacementRepository.load_editable`

- 種類: method
- シグネチャ: `def load_editable(self) -> list[dict[str, object]]`
- 場所: `engine/placement_repository.py:157`
- 責務: load_editable: 編集画面用に、配置物を保存形式の辞書の一覧にする
- 処理:
  - 1: load で配置物を読む
  - 2: 各配置物を保存形式の辞書にする
- 引数: []
- 戻り値:
  - editable: 保存形式の辞書の一覧

### `engine.placement_repository.PlacementRepository.save_editable`

- 種類: method
- シグネチャ: `def save_editable(self, editable: list[dict[str, object]]) -> None`
- 場所: `engine/placement_repository.py:174`
- 責務: save_editable: 編集画面の配置物を厳格に検証し、原子的に保存する
- 処理:
  - 1: 各項目を _parse で検証する
  - 2: id とタグが重複していないか確かめる
  - 3: objects の形で write_text_atomic により保存する
- 引数:
  - editable: 編集画面の配置物の辞書の一覧
- 戻り値: []

### `engine.placement_repository.PlacementRepository.tags`

- 種類: method
- シグネチャ: `def tags(self) -> list[str]`
- 場所: `engine/placement_repository.py:201`
- 責務: tags: 配置物に付いたタグを名前順に返す
- 処理:
  - 1: load の配置物から、空でないタグを集める
  - 2: 名前順に並べる
- 引数: []
- 戻り値:
  - tags: 並んだタグの一覧

### `engine.placement_repository.normalize_tag`

- 種類: function
- シグネチャ: `def normalize_tag(tag: str) -> str`
- 場所: `engine/placement_repository.py:26`
- 責務: normalize_tag: タグを、前後の空白を除き途中の空白を _ にまとめた形にする
- 処理:
  - 1: 前後の空白を除く
  - 2: 途中の空白の連なりを _ に置き換える
- 引数:
  - tag: 正規化前のタグ
- 戻り値:
  - normalized: 正規化したタグ

## `engine/playtest.py`

### `engine.playtest.PlaytestResult`

- 種類: class
- シグネチャ: `class PlaytestResult`
- 場所: `engine/playtest.py:43`
- 責務: PlaytestResult: プレイテスト開始の結果を、画面に出せる形で持つ
- フィールド:
  - status: started（起動した）/ blocked（検証エラーで起動しなかった）/ failed（起動に失敗した）
  - message: 画面に出す1行の説明
  - diagnostics: 検証で見つかった問題
  - launched: 起動した子プロセス（起動しなかった時は None）
  - restarted: 実行中だった前回のプレイテストを止めて起動したか

### `engine.playtest.PlaytestIdentityError`

- 種類: class
- シグネチャ: `class PlaytestIdentityError(OSError)`
- 場所: `engine/playtest.py:267`
- 責務: 前回のプレイテストを起動したものだと確かめられないときに送出し、止めずに利用者へ知らせる
- フィールド:
  - なし: メッセージだけを持つ（OSErrorと同じ扱い）

### `engine.playtest.PlaytestService`

- 種類: class
- シグネチャ: `class PlaytestService`
- 場所: `engine/playtest.py:282`
- 責務: PlaytestService: 診断で問題がないことを確かめてから、プロジェクトのゲームを1つだけ起動する
- フィールド:
  - manifest_path: 対象の engine_project.json（取り違え防止のため明示する）
  - godot_options: Godot起動へ渡す追加指定（executable・headless・test_frames・seed）
  - root: マニフェストのあるフォルダー
  - state_path: 起動したプロセスのpidを書く状態記録（tmp 配下）のパス

### `engine.playtest.PlaytestService.running_pid`

- 種類: method
- シグネチャ: `def running_pid(self) -> int | None`
- 場所: `engine/playtest.py:313`
- 責務: running_pid: 前回のプレイテストが今も動いていればそのpidを返す
- 戻り値:
  - pid: 動作中のpid。なければNone（記録も消す）
- 副作用:
  - 動いていない記録は削除する

### `engine.playtest.PlaytestService.is_running`

- 種類: method
- シグネチャ: `def is_running(self) -> bool`
- 場所: `engine/playtest.py:366`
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
- 場所: `engine/playtest.py:389`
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
- シグネチャ: `def start(self, runtime: str | None=None) -> PlaytestResult`
- 場所: `engine/playtest.py:429`
- 責務: start: 検証→（実行中なら停止）→起動までを1回で行い、結果を返す
- 処理:
  - 1: プロジェクトを診断し、エラーがあれば起動せず blocked を返す
  - 2: 前回のプレイテストが動いていれば止める（常に最新の1つだけを動かす）
  - 3: 指定ランタイム（省略時は定義の runtimes の先頭）で起動し、pidを記録する。
  - 画面で遊ぶ Godot版（headless・test_frames・evaluation_log なし）には会話の監視を付ける
- 引数:
  - runtime: godot または python。None（省略）なら定義の runtimes の先頭
- 戻り値:
  - result: PlaytestResult
- 副作用:
  - 子プロセスを起動し、tmp/playtest.json にpidを書く。前回の子プロセスを止める
- エラー:
  - 起動の失敗は例外にせず failed で返す

## `engine/playtest_ui.py`

### `engine.playtest_ui.PlaytestLauncher`

- 種類: class
- シグネチャ: `class PlaytestLauncher`
- 場所: `engine/playtest_ui.py:219`
- 責務: PlaytestLauncher: エディターの「保存してテスト」を、検証と起動をUIスレッドの外で行い画面を止めずに進める
- 処理:
  - 1: 保存（save）はUIスレッドで行い、失敗・取消なら起動しない
  - 2: 保存に成功したら start_playtest で検証と起動をワーカーに任せ、root.after で完了を確かめる
  - 3: 完了したら report_start_result で結果を画面に出す
  - 4: 起動中の再押しは無視し、窓を閉じたら after を取り消して結果を捨てる
- フィールド:
  - root: 親ウィンドウ（閉じた時に後片付けする）
  - project_dir: 対象プロジェクトのフォルダー（engine_project.json がある場所）
  - status: 状態表示の変数
  - runtime: godot または python。None（省略）なら定義の runtimes の先頭
  - _future: 起動中の結果（起動中でなければNone）
  - _after_id: 次の完了確認の予約ID（予約がなければNone）

### `engine.playtest_ui.PlaytestLauncher.busy`

- 種類: method
- シグネチャ: `def busy(self) -> bool`
- 場所: `engine/playtest_ui.py:270`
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
- 場所: `engine/playtest_ui.py:291`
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
- 場所: `engine/playtest_ui.py:363`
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
- シグネチャ: `def playtest(root: tk.Misc, project_dir: Path, status: tk.StringVar, runtime: str | None=None) -> PlaytestResult`
- 場所: `engine/playtest_ui.py:101`
- 責務: playtest: 検証してプレイテストを起動（実行中なら再起動）し、結果を画面に出す（同期版。エディター用）
- 処理:
  - 1: PlaytestService で検証→（実行中なら停止）→起動する。UIスレッドで完了まで待つ
  - 2: _show_result で結果を画面に出す
- 引数:
  - root: 親ウィンドウ
  - project_dir: 対象プロジェクトのフォルダー（engine_project.json がある場所）
  - status: 状態表示の変数
  - runtime: godot または python。None（省略）なら定義の runtimes の先頭
- 戻り値:
  - result: プレイテストの結果
- 副作用:
  - ゲームの子プロセスを起動し、実行中の前回分を止める。エディターの編集状態は変えない

### `engine.playtest_ui.start_playtest`

- 種類: function
- シグネチャ: `def start_playtest(project_dir: Path, runtime: str | None=None) -> Future[PlaytestResult]`
- 場所: `engine/playtest_ui.py:135`
- 責務: start_playtest: エンジン画面のプレイテスト起動（検証・停止・起動）を、UIスレッドの外（ワーカー）で始める
- 処理:
  - 1: PlaytestService を呼び出し側スレッドで作り、対象を固定する
  - 2: 呼び出し側（UI）スレッドで gc.collect し、閉じた画面のTk変数やTkインタープリタをワーカー側で破棄させない
  - 3: 別スレッドで start を呼ぶ。ワーカーは開始前に cancel されていないか確かめる
  - 4: 結果を受け取る Future を返す（UIスレッドは完了を after のポーリングで確かめる）
- 引数:
  - project_dir: 対象プロジェクトのフォルダー（engine_project.json がある場所）
  - runtime: godot または python。None（省略）なら定義の runtimes の先頭
- 戻り値:
  - future: PlaytestResult を持つ Future（例外は結果として持つ）
- 副作用:
  - ワーカースレッドを1つ起動する。Tkの操作はしない

### `engine.playtest_ui.report_start_result`

- 種類: function
- シグネチャ: `def report_start_result(root: tk.Misc, project_dir: Path, status: tk.StringVar, future: Future[PlaytestResult], update_status: bool=True, origin: str | None=None) -> PlaytestResult | None`
- 場所: `engine/playtest_ui.py:179`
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
  - origin: 通知に付ける起動元の表示名（省略時は付けない）
- 戻り値:
  - result: 起動の結果。例外で失敗したときはNone
- 副作用:
  - 状態表示を変える。失敗・診断の画面を出すことがある
- エラー:
  - 例外は送出しない（エラー画面で伝える）

### `engine.playtest_ui.playtest_running`

- 種類: function
- シグネチャ: `def playtest_running(project_dir: Path) -> bool`
- 場所: `engine/playtest_ui.py:409`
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
- 場所: `engine/playtest_ui.py:433`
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
- シグネチャ: `def report_stop_result(root: tk.Misc, status: tk.StringVar, future: Future[bool], origin: str | None=None) -> None`
- 場所: `engine/playtest_ui.py:471`
- 責務: report_stop_result: 完了した停止の結果を状態表示に出す（UIスレッドで呼ぶ）
- 処理:
  - 1: Future の結果を取り出す。完了していることは呼び出し側が確かめている
  - 2: 止めた・止めるものがなかった・止められなかったのいずれかを状態表示に出す
  - 3: 止められなかったときはエラー画面を出す
- 引数:
  - root: 親ウィンドウ
  - status: 状態表示の変数
  - future: start_stop_playtest が返した、完了済みの Future
  - origin: 通知に付ける起動元の表示名（省略時は付けない）
- 戻り値: []
- 副作用:
  - 状態表示を変える。失敗時はエラー画面を出す
- エラー:
  - OSError 以外の例外は呼び出し側へそのまま送出する

## `engine/process_launcher.py`

### `engine.process_launcher.LaunchedProcess`

- 種類: class
- シグネチャ: `class LaunchedProcess`
- 場所: `engine/process_launcher.py:73`
- 責務: LaunchedProcess: 待たずに監視できる子プロセスと、その診断ログを持つ
- フィールド:
  - process: 起動した子プロセス
  - log_path: 出力を書いたUTF-8のログファイルのパス

### `engine.process_launcher.LaunchedProcess.poll`

- 種類: method
- シグネチャ: `def poll(self) -> int | None`
- 場所: `engine/process_launcher.py:91`
- 責務: poll: 子プロセスがまだ動いているかを調べる（待たない）
- 処理:
  - 1: Popen.poll を呼ぶ
- 引数: []
- 戻り値:
  - returncode: 終了していれば終了コード、動作中なら None

### `engine.process_launcher.LaunchedProcess.consume_engine_stop`

- 種類: method
- シグネチャ: `def consume_engine_stop(self) -> bool`
- 場所: `engine/process_launcher.py:101`
- 責務: このプロセスがエンジンの再起動・停止で止められたかを返し、記録を消す
- 処理: pidの停止記録を1回だけ取り出す
- 引数: {}
- 戻り値: エンジンが止めたならTrue、勝手に終了したならFalse（bool）
- 副作用: 停止記録を削除する

### `engine.process_launcher.LaunchedProcess.log_tail`

- 種類: method
- シグネチャ: `def log_tail(self, max_bytes: int=8192) -> str`
- 場所: `engine/process_launcher.py:119`
- 責務: log_tail: ログの末尾だけを読んで返す（大きなログを全部読まない）
- 処理:
  - 1: ファイルの末尾から max_bytes 分だけ読む
  - 2: UTF-8 として読み、不正な文字は置き換える
- 引数:
  - max_bytes: 読む最大バイト数（既定は8192）
- 戻り値:
  - text: ログの末尾の文字列

### `engine.process_launcher.ProcessLauncher`

- 種類: class
- シグネチャ: `class ProcessLauncher`
- 場所: `engine/process_launcher.py:137`
- 責務: ProcessLauncher: プロジェクトのスクリプトや Godot ランタイムを、診断ログつきで起動する
- フィールド:
  - manifest: 起動対象のプロジェクトの定義
  - log_dir: 診断ログの保存先（既定はプロジェクトの tmp/launch_logs）

### `engine.process_launcher.ProcessLauncher.launch_game`

- 種類: method
- シグネチャ: `def launch_game(self) -> LaunchedProcess`
- 場所: `engine/process_launcher.py:156`
- 責務: launch_game: プロジェクトの entrypoint（ゲーム）を起動する
- 処理:
  - 1: entrypoint を _launch に渡す
- 引数: []
- 戻り値:
  - launched: 起動したプロセス（LaunchedProcess）

### `engine.process_launcher.ProcessLauncher.launch_editor`

- 種類: method
- シグネチャ: `def launch_editor(self, editor_id: str) -> LaunchedProcess`
- 場所: `engine/process_launcher.py:174`
- 責務: launch_editor: 指定したエディターのスクリプトを起動する
- 処理:
  - 1: manifest から editor_id のスクリプトを得る
  - 2: _launch で起動する
- 引数:
  - editor_id: エディターのID
- 戻り値:
  - launched: 起動したプロセス（LaunchedProcess）

### `engine.process_launcher.ProcessLauncher.launch_godot`

- 種類: method
- シグネチャ: `def launch_godot(self, *, executable: Path | None=None, headless: bool=False, test_frames: int | None=None, seed: int | None=None, evaluation_log: Path | None=None, watch_content: bool=False) -> LaunchedProcess`
- 場所: `engine/process_launcher.py:199`
- 責務: launch_godot: 標準プロジェクトを Godot で起動し、終了を待たずに返す
- 処理:
  - 1: 標準プロジェクトかを確かめる
  - 2: prepare_godot_invocation で検証と引数の組み立てを同期的に行う
  - 3: watch_content が真なら、ゲーム側の引数（-- の後ろ）の末尾へ --watch-content を足す
  - 4: launch_prepared_godot で起動する
- 引数:
  - executable: Godotの実行ファイル（省略可）
  - headless: 画面なしで実行するか
  - test_frames: 終了するフレーム数（省略可）
  - seed: 乱数の種（省略可）
  - evaluation_log: 評価ログの出力先（省略可）
  - watch_content: 起動中に会話データの変更を読み直させるか（プレイテストだけが使う）
- 戻り値:
  - launched: 起動したプロセス（LaunchedProcess）

### `engine.process_launcher.ProcessLauncher.prepare_godot_async`

- 種類: method
- シグネチャ: `def prepare_godot_async(self, *, executable: Path | None=None, headless: bool=False, test_frames: int | None=None, seed: int | None=None, evaluation_log: Path | None=None) -> Future[GodotInvocation]`
- 場所: `engine/process_launcher.py:247`
- 責務: prepare_godot_async: Godot起動の準備を非同期に行い、結果の Future を返す（起動はしない）
- 処理:
  - 1: 引数と選択中の定義を渡して prepare_godot_invocation_async を呼ぶ
  - 2: 起動するかどうかは呼び出し側が決める
- 引数:
  - executable: Godotの実行ファイル（省略可）
  - headless: 画面なしで実行するか
  - test_frames: 終了するフレーム数（省略可）
  - seed: 乱数の種（省略可）
  - evaluation_log: 評価ログの出力先（省略可）
- 戻り値:
  - future: GodotInvocation を持つ Future

### `engine.process_launcher.ProcessLauncher.launch_prepared_godot`

- 種類: method
- シグネチャ: `def launch_prepared_godot(self, invocation: GodotInvocation) -> LaunchedProcess`
- 場所: `engine/process_launcher.py:289`
- 責務: launch_prepared_godot: 準備済みの Godot 起動引数で起動する
- 処理:
  - 1: 型と選択が準備時から変わっていないか確かめる
  - 2: _launch_command で起動する
- 引数:
  - invocation: 準備済みの GodotInvocation
- 戻り値:
  - launched: 起動したプロセス（LaunchedProcess）
- エラー:
  - TypeError: 型が違う場合
  - ValueError: 選択が変わっている場合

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

### `engine.project_creator.TemplateError`

- 種類: class
- シグネチャ: `class TemplateError(ValueError)`
- 場所: `engine/project_creator.py:30`
- 責務: TemplateError: テンプレートの定義が壊れている、または見つからない時の例外を表す
- フィールド: []
- 補足:
  - 独自のフィールドは持たない。説明文は ValueError と同じく str(error) で得る

### `engine.project_creator.ProjectTemplate`

- 種類: class
- シグネチャ: `class ProjectTemplate`
- 場所: `engine/project_creator.py:49`
- 責務: ProjectTemplate: 新規プロジェクトの雛形1つ分の説明と置き場所を持つ
- フィールド:
  - id: テンプレートID（フォルダー名と一致）
  - label: 画面に表示する名前
  - description: 用途の短い説明
  - runtime: 必要なランタイム
  - root: テンプレートのフォルダー
  - directories: 作成時に空でも用意するフォルダー
  - text_files: プレースホルダー name を置換する対象ファイル（files からの相対パス）

### `engine.project_creator.ProjectCreator`

- 種類: class
- シグネチャ: `class ProjectCreator`
- 場所: `engine/project_creator.py:141`
- 責務: ProjectCreator: テンプレートの一覧取得と、テンプレートからの新規プロジェクト作成を担当する
- フィールド:
  - templates_dir: テンプレートを置いたフォルダー

### `engine.project_creator.ProjectCreator.list_templates`

- 種類: method
- シグネチャ: `def list_templates(self) -> list[ProjectTemplate]`
- 場所: `engine/project_creator.py:169`
- 責務: list_templates: テンプレートフォルダーの中で template.json を持つテンプレートを一覧にする
- 処理:
  - 1: テンプレートフォルダーが無ければ TemplateError にする
  - 2: 名前順に並べ、template.json のあるフォルダーを load_template で読む
- 引数: []
- 戻り値:
  - templates: ProjectTemplate の一覧

### `engine.project_creator.ProjectCreator.get_template`

- 種類: method
- シグネチャ: `def get_template(self, template_id: str) -> ProjectTemplate`
- 場所: `engine/project_creator.py:193`
- 責務: get_template: IDでテンプレートを1件取り出す
- 処理:
  - 1: list_templates の結果から template.id が一致するものを探す
  - 2: 無ければ TemplateError にする
- 引数:
  - template_id: テンプレートID
- 戻り値:
  - template: 見つかったテンプレート

### `engine.project_creator.ProjectCreator.create_project`

- 種類: method
- シグネチャ: `def create_project(self, parent: Path, name: str, template_id: str=DEFAULT_TEMPLATE_ID) -> Path`
- 場所: `engine/project_creator.py:225`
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
- 場所: `engine/project_creator.py:94`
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

### `engine.project_diagnostics.Diagnostic`

- 種類: class
- シグネチャ: `class Diagnostic`
- 場所: `engine/project_diagnostics.py:42`
- 責務: Diagnostic: 診断1件（重大度・コード・説明・対象ファイル）を表す
- フィールド:
  - severity: error（起動できない・保存できない）/ warning（読み込み時に捨てられる等）/ info
  - code: 機械で扱う短い識別子
  - message: 利用者に見せる説明
  - file: プロジェクトルートからの相対パス（無ければ空）

### `engine.project_diagnostics.diagnose_project`

- 種類: function
- シグネチャ: `def diagnose_project(manifest_path: Path) -> list[Diagnostic]`
- 場所: `engine/project_diagnostics.py:90`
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
- 場所: `engine/project_diagnostics.py:205`
- 責務: summarize: 診断の件数を重大度ごとに数える
- 引数:
  - diagnostics: 診断の一覧
- 戻り値:
  - counts: 重大度 → 件数

### `engine.project_diagnostics.to_json`

- 種類: function
- シグネチャ: `def to_json(diagnostics: list[Diagnostic]) -> str`
- 場所: `engine/project_diagnostics.py:226`
- 責務: to_json: 診断の一覧を、CLI・自動評価が読むJSON文字列にする
- 処理:
  - 1: summarize で重大度ごとの件数を作る
  - 2: 件数と診断の一覧を ensure_ascii=False の整形済みJSONにする
- 引数:
  - diagnostics: 診断の一覧
- 戻り値:
  - text: 整形したJSON文字列

## `engine/project_manifest.py`

### `engine.project_manifest.ProjectManifest`

- 種類: class
- シグネチャ: `class ProjectManifest`
- 場所: `engine/project_manifest.py:31`
- 責務: ProjectManifest: 検証済みのエンジンプロジェクトのパスと名前を持つ
- フィールド:
  - schema_version: マニフェストの版
  - name: プロジェクト名
  - project_type: プロジェクトの種類（省略時は standard）
  - root: プロジェクトのフォルダー
  - entrypoint: 起動するゲームのファイル
  - editors: エディター定義の一覧
  - content: 名前つきコンテンツのパス
  - content_manifest: 外部のコンテンツ用マニフェスト（無ければ None）
  - runtimes: 選べる実行方式の一覧（先頭が既定。省略時は python だけ）

### `engine.project_manifest.ProjectManifest.editor`

- 種類: method
- シグネチャ: `def editor(self, editor_id: str) -> EditorDefinition`
- 場所: `engine/project_manifest.py:59`
- 責務: editor: IDでエディター定義を1件取り出す
- 処理:
  - 1: editors を先頭から比べ、id が一致するものを返す
  - 2: 無ければ KeyError にする
- 引数:
  - editor_id: エディターのID
- 戻り値:
  - editor: 見つかったエディター定義

## `engine/project_workspace.py`

### `engine.project_workspace.ProjectWorkspace`

- 種類: class
- シグネチャ: `class ProjectWorkspace`
- 場所: `engine/project_workspace.py:74`
- 責務: 開いているプロジェクトの作業画面（実行・エディター・プレイテスト・診断）を描き、その操作を担当する
- フィールド:
  - root: 親のTkウィンドウ
  - status: 状態表示の変数（エンジンの画面と共有する）
  - monitor: 起動の終了監視と予約の取り消し
  - manifest: 表示しているプロジェクトの定義（ホームでは None）
  - manifest_path: 表示しているプロジェクトの定義ファイル（診断に使う）
  - launcher: プロセス起動の担当（ホームでは None）
  - _frame: 作業画面の枠（作り直すたびに置き換える）
  - _playtest_state: プレイテストの表示文言の変数（起動中・停止中）
  - _runtime: 選んでいる実行方式の変数（画面を作り直すと定義の先頭に戻る）
  - _runtime_buttons: 実行方式の選択部品（選択肢が1つなら空）
  - _godot_future: Godot起動の準備の結果（無ければ None）
  - _playtest_futures: プロジェクトのフォルダーごとの、プレイテスト起動の結果
  - _stop_futures: プロジェクトのフォルダーごとの、プレイテスト停止の結果
  - _run_button: 実行ボタン（Godot準備の間は押せない）
  - _playtest_button: プレイテストのボタン（起動中は押せない）
  - _stop_button: 停止のボタン（停止中は押せない）

### `engine.project_workspace.ProjectWorkspace.show`

- 種類: method
- シグネチャ: `def show(self, manifest: ProjectManifest, launcher: ProcessLauncher, manifest_path: Path) -> None`
- 場所: `engine/project_workspace.py:134`
- 責務: 開くプロジェクトを作業画面に表示し、画面を組み立てる
- 処理:
  - 1: leave で前の表示の準備と状態確認を取り消す
  - 2: 定義・定義ファイル・起動担当を受け取り、部品を作り直す
  - 3: 状態表示の定期確認を1つ始める（最初の確認はすぐ行う）
- 引数:
  - manifest: 表示する定義
  - launcher: その定義で起動する担当
  - manifest_path: その定義を読んだファイル
- 戻り値: []
- 副作用: 古い作業画面の部品を置き換える。起動・停止の完了確認は残す

### `engine.project_workspace.ProjectWorkspace.leave`

- 種類: method
- シグネチャ: `def leave(self) -> None`
- 場所: `engine/project_workspace.py:156`
- 責務: 作業画面を離れる。準備中のGodot版と状態確認を取り消し、起動済みの監視と起動・停止の完了確認は続ける
- 処理:
  - 1: Godot準備を取り消す（古い選択でゲームを起動しない）
  - 2: 状態確認の予約を取り消す
  - 3: 部品を壊し、定義と起動担当を外す
- 引数: []
- 戻り値: []
- 副作用: 作業画面の部品を消す。予約を取り消す

## `engine/room_definition.py`

### `engine.room_definition.RoomDefinition`

- 種類: class
- シグネチャ: `class RoomDefinition`
- 場所: `engine/room_definition.py:28`
- 責務: RoomDefinition: 検証済みの部屋の形・動作範囲・描画設定を持つ
- フィールド:
  - width: 部屋の幅（px）
  - height: 部屋の高さ（px）
  - fps: 毎秒のフレーム数
  - movement_bounds: キャラクターが動ける範囲（部屋の内側）
  - water_rest_area: 水辺の休憩エリアの範囲（部屋の内側）
  - conversation_distance: 会話を始める距離
  - mote_*: 浮遊する粒（数・範囲・速さ・大きさ・色・透明度）
  - gradient_*: 背景の上から下への色の帯（色・帯の高さ）
  - polygon_layers: 背景に描く多角形の層（色と頂点の並び）
  - vignette_*: 周辺の暗い縁の描き方（色・幅・角の丸み・透明度）

## `engine/room_renderer.py`

### `engine.room_renderer.RoomRenderer`

- 種類: class
- シグネチャ: `class RoomRenderer`
- 場所: `engine/room_renderer.py:16`
- 責務: RoomRenderer: 検証済みの部屋の定義から、静止した背景を描く
- フィールド:
  - definition: 描画に使う部屋の定義

### `engine.room_renderer.RoomRenderer.render`

- 種類: method
- シグネチャ: `def render(self) -> pygame.Surface`
- 場所: `engine/room_renderer.py:36`
- 責務: render: 背景の画像を1枚作る
- 処理:
  - 1: 上から下への色の帯を描く
  - 2: 多角形の層を順に描く
  - 3: 周辺の暗い縁を重ねる
- 引数: []
- 戻り値:
  - surface: 背景の pygame.Surface

## `engine/room_repository.py`

### `engine.room_repository.RoomRepository`

- 種類: class
- シグネチャ: `class RoomRepository`
- 場所: `engine/room_repository.py:18`
- 責務: RoomRepository: 1つのJSONの部屋定義を読み込み、検証する
- フィールド:
  - data_path: 部屋JSONの場所

### `engine.room_repository.RoomRepository.load`

- 種類: method
- シグネチャ: `def load(self) -> RoomDefinition`
- 場所: `engine/room_repository.py:38`
- 責務: load: 部屋の定義を読み、検証して RoomDefinition にする
- 処理:
  - 1: schema_version が1か確かめ、NaN などの定数を拒否する
  - 2: サイズ（16:9・範囲内）と各項目の範囲を検証する
  - 3: 移動範囲と水辺の範囲が部屋の内側か確かめ、RoomDefinition にまとめる
- 引数: []
- 戻り値:
  - room: 検証済みの部屋の定義

## `engine/scroll_frame.py`

### `engine.scroll_frame.ScrollFrame`

- 種類: class
- シグネチャ: `class ScrollFrame(ttk.Frame)`
- 場所: `engine/scroll_frame.py:38`
- 責務: ScrollFrame: ウィンドウが小さい時だけスクロールバーを出す枠。中身は body に置く
- フィールド:
  - canvas: スクロールさせる描画面
  - scrollbar: 縦のスクロールバー
  - hscrollbar: 横のスクロールバー
  - body: 利用者が部品を置く中身の枠

### `engine.scroll_frame.ScrollFrame.scrollbar_visible`

- 種類: method
- シグネチャ: `def scrollbar_visible(self) -> bool`
- 場所: `engine/scroll_frame.py:70`
- 責務: scrollbar_visible: 縦のスクロールバーが今出ているかを返す
- 処理:
  - 1: 表示状態の記録の v を返す
- 引数: []
- 戻り値:
  - visible: 出ていれば True（bool）

### `engine.scroll_frame.ScrollFrame.hscrollbar_visible`

- 種類: method
- シグネチャ: `def hscrollbar_visible(self) -> bool`
- 場所: `engine/scroll_frame.py:86`
- 責務: hscrollbar_visible: 横のスクロールバーが今出ているかを返す
- 処理:
  - 1: 表示状態の記録の h を返す
- 引数: []
- 戻り値:
  - visible: 出ていれば True（bool）

### `engine.scroll_frame.fit_to_body`

- 種類: function
- シグネチャ: `def fit_to_body(scroll: ScrollFrame) -> None`
- 場所: `engine/scroll_frame.py:178`
- 責務: ScrollFrame の要求サイズを中身に合わせ、ウィンドウが中身の大きさで開くようにする
- 処理: 中身の要求サイズを調べ、画面に入る高さまでを描画面の要求サイズにする。超える分はスクロールで届く。中身を作り終えた後に呼ぶ
- 引数:
  - scroll: 中身を置き終えた ScrollFrame
- 戻り値: []

### `engine.scroll_frame.opening_geometry`

- 種類: function
- シグネチャ: `def opening_geometry(width: int, height: int, min_width: int, min_height: int, screen_width: int, screen_height: int) -> str`
- 場所: `engine/scroll_frame.py:190`
- 責務: 窓を画面に収まる大きさと位置で開くための geometry 文字列を計算する（Tk に触れない純粋な計算）
- 処理: 高さと幅を最小サイズと画面の余白の内に収める。画面に余裕があれば位置を OS に任せ、余裕がなければ上端に寄せて左右中央に置く
- 引数:
  - width: 希望の幅(px)
  - height: 希望の高さ(px)
  - min_width: 最小の幅(px)
  - min_height: 最小の高さ(px)
  - screen_width: 画面の幅(px)
  - screen_height: 画面の高さ(px)
- 戻り値:
  - geometry: Tk の geometry 文字列（'幅x高さ' または '幅x高さ+x+y'）

### `engine.scroll_frame.open_within_screen`

- 種類: function
- シグネチャ: `def open_within_screen(window: tk.Tk | tk.Toplevel, width: int, height: int) -> None`
- 場所: `engine/scroll_frame.py:213`
- 責務: 窓を画面に収まる大きさと位置で開く
- 処理: 窓の最小サイズと画面の大きさを読み、opening_geometry の結果を geometry へ渡す。minsize を設定した後に呼ぶ
- 引数:
  - window: 開く窓（Tk root または Toplevel）
  - width: 希望の幅(px)
  - height: 希望の高さ(px)
- 戻り値: []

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

### `engine.ui_theme.readable_text`

- 種類: function
- シグネチャ: `def readable_text(background: str) -> str`
- 場所: `engine/ui_theme.py:183`
- 責務: readable_text: 背景色の上で読める文字色（コントラスト比4.5以上）を選ぶ
- 処理:
  - 1: テーマの文字色と背景色を、背景とのコントラスト比の高い順に並べる
  - 2: 足りない場合に備えて、純白と純黒を同じ順に並べ、テーマの2色の後ろに加える
  - 3: 並んだ候補のうち、4.5以上の最初の色を返す
- 引数:
  - background: 背景色（#rrggbb）
- 戻り値:
  - colour: 文字色（#rrggbb）

### `engine.ui_theme.contrast_ratio`

- 種類: function
- シグネチャ: `def contrast_ratio(foreground: str, background: str) -> float`
- 場所: `engine/ui_theme.py:216`
- 責務: contrast_ratio: 2色の WCAG コントラスト比を求める
- 処理:
  - 1: 2色の相対輝度を求める
  - 2: 明るい方と暗い方から (明+0.05)/(暗+0.05) を計算する
- 引数:
  - foreground: 文字色（#rrggbb）
  - background: 背景色（#rrggbb）
- 戻り値:
  - ratio: コントラスト比（1以上）

### `engine.ui_theme.relative_luminance`

- 種類: function
- シグネチャ: `def relative_luminance(color: str) -> float`
- 場所: `engine/ui_theme.py:239`
- 責務: relative_luminance: #rrggbb 色の WCAG 相対輝度を求める
- 処理:
  - 1: 各チャンネルを 0〜1 にし、ガンマを戻す
  - 2: 0.2126・0.7152・0.0722 の重みで合計する
- 引数:
  - color: #rrggbb 形式の色
- 戻り値:
  - luminance: 相対輝度（0〜1）

## `engine/user_settings.py`

### `engine.user_settings.UserSettings`

- 種類: class
- シグネチャ: `class UserSettings`
- 場所: `engine/user_settings.py:32`
- 責務: 利用者設定の値を持つ。読み書きは SettingsStore が行う
- フィールド:
  - recent_projects: 最近開いた定義ファイルの絶対パス（新しい順、同じパスは1つ、最大5件）
  - godot_path: 利用者が指定した Godot 実行ファイルの絶対パス（None なら自動検出）

### `engine.user_settings.UserSettings.remember_project`

- 種類: method
- シグネチャ: `def remember_project(self, manifest_path: Path) -> UserSettings`
- 場所: `engine/user_settings.py:44`
- 責務: 指定の定義を最近のプロジェクトの先頭に入れた設定を作る
- 処理: 同じパス（Windows は大文字小文字を区別しない）を外して先頭に置き、最大件数で切る
- 引数:
  - manifest_path: 開けた定義ファイルの絶対パス
- 戻り値: 更新した UserSettings（元の値は変えない）

### `engine.user_settings.UserSettings.forget_project`

- 種類: method
- シグネチャ: `def forget_project(self, path_text: str) -> UserSettings`
- 場所: `engine/user_settings.py:60`
- 責務: 指定の定義を最近のプロジェクトの一覧から外した設定を作る
- 処理: 同じパスの項目を一覧から取り除く。プロジェクトのファイルには触れない
- 引数:
  - path_text: 一覧から外す定義ファイルのパスの文字列
- 戻り値: 更新した UserSettings（元の値は変えない）

### `engine.user_settings.UserSettings.with_godot_path`

- 種類: method
- シグネチャ: `def with_godot_path(self, godot_path: str | None) -> UserSettings`
- 場所: `engine/user_settings.py:74`
- 責務: Godot の指定を変えた設定を作る
- 処理: godot_path だけを置き換える。None にすると自動検出へ戻る
- 引数:
  - godot_path: 指定する Godot 実行ファイルの絶対パス（None で自動検出）
- 戻り値: 更新した UserSettings（元の値は変えない）

### `engine.user_settings.SettingsStore`

- 種類: class
- シグネチャ: `class SettingsStore`
- 場所: `engine/user_settings.py:179`
- 責務: 利用者設定ファイルを読み、原子的に保存する
- フィールド:
  - _path: 保存先を指定した場合のパス（None なら利用時に既定の場所を使う）

### `engine.user_settings.SettingsStore.path`

- 種類: method
- シグネチャ: `def path(self) -> Path`
- 場所: `engine/user_settings.py:198`
- 責務: 今の保存先を返す
- 処理: 指定があればそれを、無ければ既定の場所を返す
- 引数: []
- 戻り値: settings.json の絶対パス

### `engine.user_settings.SettingsStore.load`

- 種類: method
- シグネチャ: `def load(self) -> tuple[UserSettings, str | None]`
- 場所: `engine/user_settings.py:211`
- 責務: 設定を読む。無い・壊れている時は既定値で動けるようにする
- 処理:
  - 1: ファイルが無ければ既定値を返す（問題なし）
  - 2: 読めない・形が違う時は既定値と理由を返す。ファイルは消さない
- 引数: []
- 戻り値: (設定, 問題の文。問題が無ければ None)

### `engine.user_settings.SettingsStore.save`

- 種類: method
- シグネチャ: `def save(self, settings: UserSettings) -> Path | None`
- 場所: `engine/user_settings.py:239`
- 責務: 設定を保存する。壊れたファイルは上書きせず退避してから保存する。ほかのエンジンの同時の保存を待つ
- 処理:
  - 1: 保存先のフォルダーを作る
  - 2: 排他ロックを取る（ほかのエンジンの保存が終わるまで待つ）
  - 3: 既存ファイルの扱い・書込みは _save_locked と同じ（壊れたファイルの退避、原子的な保存）
- 引数:
  - settings: 保存する設定
- 戻り値: 壊れたファイルを退避した先のパス（退避しなかった時は None）
- 副作用: 設定ファイルを書き換える。壊れたファイルを退避する。ロックファイルを作る
- エラー: OSError: 保存・退避・読込・ロックの失敗（呼び出し側が理由を表示する）

### `engine.user_settings.SettingsStore.update`

- 種類: method
- シグネチャ: `def update(self, change: Callable[[UserSettings], UserSettings], current: UserSettings) -> tuple[UserSettings, Path | None]`
- 場所: `engine/user_settings.py:262`
- 責務: 最新の設定を読み、変更を当てて保存する。ほかのエンジンの変更を消さない
- 処理:
  - 1: 保存先のフォルダーを作り、排他ロックを取る
  - 2: 最新のファイルを読む。無い・壊れている・UTF-8 として読めない時は current を元にする（壊れたファイルは保存時に退避される）
  - 3: 読めない（権限など）時は何も書かず OSError にする
  - 4: 読んだ設定に change を当て、_save_locked で保存する
- 引数:
  - change: 最新の設定を受けて、変更した設定を返す関数（元の値は変えない想定）
  - current: ファイルが使えない時の元になる設定（呼び出し側のメモリの値）
- 戻り値: (保存した設定, 退避した先のパス。退避しなかった時は None)
- 副作用: 設定ファイルを書き換える。壊れたファイルを退避する。ロックファイルを作る
- エラー: OSError: ロックが取れない・読めない・保存できない時（呼び出し側が理由を表示する）

### `engine.user_settings.SettingsStore.latest`

- 種類: method
- シグネチャ: `def latest(self) -> UserSettings | None`
- 場所: `engine/user_settings.py:283`
- 責務: 今の保存先から最新の設定を読む。読めない時は None にして、呼び出し側のメモリを保てるようにする
- 処理: ロックを取らずに読む（保存は原子的な差し替えなので途中の内容は見えない）。無い・読めない・形が不正なら None
- 引数: []
- 戻り値: 読めた設定（無い・壊れている・読めない時は None）
- 副作用: なし（読むだけ。通知も出さない）

### `engine.user_settings.default_settings_path`

- 種類: function
- シグネチャ: `def default_settings_path() -> Path`
- 場所: `engine/user_settings.py:89`
- 責務: 利用者設定ファイルの保存先を決める
- 処理:
  - 1: 環境変数 OBAKE_ENGINE_SETTINGS があれば、そのパスを使う
  - 2: Windows は %LOCALAPPDATA%（無ければ ~/AppData/Local）の obake-engine の下に置く
  - 3: それ以外は XDG_CONFIG_HOME（無ければ ~/.config）の obake-engine の下に置く
- 引数: []
- 戻り値: settings.json の絶対パス

### `engine.user_settings.describe_json_error`

- 種類: function
- シグネチャ: `def describe_json_error(exc: json.JSONDecodeError) -> str`
- 場所: `engine/user_settings.py:124`
- 責務: JSON の解析失敗を、利用者に分かる位置付きの日本語にする
- 処理: 行と列（1始まり）を使って文を作る
- 引数:
  - exc: json が投げた JSONDecodeError
- 戻り値: 日本語の説明の文字列

## コメントが無い・JSONが壊れている公開宣言

| 場所 | 宣言 | 状態 |
| --- | --- | --- |
| `engine/godot_runner.py:107` | `engine.godot_runner.GodotNotFoundError` | JSONが壊れている: Expecting property name enclosed in double quotes（コメント内の2行目） |
| `engine/godot_runner.py:146` | `engine.godot_runner.choose_godot` | コメントが無い |

