# engine の仕様索引

このファイルは `tools/spec/generate_spec_index.py` が生成する。直接編集せず、宣言の直前のJSON風コメントを直してから再生成する。

対象: `engine/` の公開するクラス・メソッド・関数。コードは import せず、ASTと行の読み取りだけで集めている。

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
- 場所: `engine/conversation_repository.py:84`
- 責務: 会話の段階1件を実行できる形にそろえる
- 処理: 種類ごとに必須項目を確認し、台詞の空白をまとめ、対象タグを配置物と同じ規則で整える
- 引数:
  - raw: JSONから読んだ段階
- 戻り値:
  - 正規化した段階。不正ならNone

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

## `engine/playtest.py`

### `engine.playtest.PlaytestIdentityError`

- 種類: class
- シグネチャ: `class PlaytestIdentityError(OSError)`
- 場所: `engine/playtest.py:253`
- 責務: 前回のプレイテストを起動したものだと確かめられないときに送出し、止めずに利用者へ知らせる
- フィールド:
  - なし: メッセージだけを持つ（OSErrorと同じ扱い）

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
| `engine/character_repository.py:9` | `engine.character_repository.CharacterRepository` | コメントが無い |
| `engine/character_repository.py:25` | `engine.character_repository.CharacterRepository.load` | コメントが無い |
| `engine/character_repository.py:43` | `engine.character_repository.CharacterRepository.save` | コメントが無い |
| `engine/character_repository.py:91` | `engine.character_repository.CharacterRepository.validate` | コメントが無い |
| `engine/conversation_definition.py:7` | `engine.conversation_definition.ConversationDefinition` | コメントが無い |
| `engine/conversation_repository.py:10` | `engine.conversation_repository.ConversationRepository` | コメントが無い |
| `engine/conversation_repository.py:25` | `engine.conversation_repository.ConversationRepository.load` | コメントが無い |
| `engine/conversation_repository.py:39` | `engine.conversation_repository.ConversationRepository.load_problems` | コメントが無い |
| `engine/conversation_repository.py:61` | `engine.conversation_repository.ConversationRepository.load_editable` | コメントが無い |
| `engine/conversation_repository.py:64` | `engine.conversation_repository.ConversationRepository.save_editable` | コメントが無い |
| `engine/diagnostic_editor.py:30` | `engine.diagnostic_editor.editor_id_for_diagnostic` | JSONが壊れている: Expecting property name enclosed in double quotes（コメント内の2行目） |
| `engine/diagnostics_dialog.py:27` | `engine.diagnostics_dialog.summary_text` | JSONが壊れている: Expecting property name enclosed in double quotes（コメント内の2行目） |
| `engine/diagnostics_dialog.py:57` | `engine.diagnostics_dialog.show_diagnostics` | JSONが壊れている: Expecting property name enclosed in double quotes（コメント内の2行目） |
| `engine/editor_definition.py:19` | `engine.editor_definition.EditorDefinition` | JSONが壊れている: Expecting property name enclosed in double quotes（コメント内の2行目） |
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
| `engine/manifest_loader.py:42` | `engine.manifest_loader.load_editor_edits` | JSONが壊れている: Expecting property name enclosed in double quotes（コメント内の2行目） |
| `engine/manifest_loader.py:77` | `engine.manifest_loader.load_editor_definitions` | JSONが壊れている: Expecting property name enclosed in double quotes（コメント内の2行目） |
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
| `engine/placement_repository.py:15` | `engine.placement_repository.PlacementRepository` | コメントが無い |
| `engine/placement_repository.py:31` | `engine.placement_repository.PlacementRepository.load` | コメントが無い |
| `engine/placement_repository.py:56` | `engine.placement_repository.PlacementRepository.load_problems` | コメントが無い |
| `engine/placement_repository.py:90` | `engine.placement_repository.PlacementRepository.load_editable` | コメントが無い |
| `engine/placement_repository.py:93` | `engine.placement_repository.PlacementRepository.save_editable` | コメントが無い |
| `engine/placement_repository.py:109` | `engine.placement_repository.PlacementRepository.tags` | コメントが無い |
| `engine/placement_repository.py:10` | `engine.placement_repository.normalize_tag` | コメントが無い |
| `engine/playtest.py:29` | `engine.playtest.PlaytestResult` | コメントが無い |
| `engine/playtest.py:257` | `engine.playtest.PlaytestService` | コメントが無い |
| `engine/playtest.py:288` | `engine.playtest.PlaytestService.running_pid` | JSONが壊れている: Expecting property name enclosed in double quotes（コメント内の2行目） |
| `engine/playtest.py:341` | `engine.playtest.PlaytestService.is_running` | JSONが壊れている: Expecting property name enclosed in double quotes（コメント内の2行目） |
| `engine/playtest.py:364` | `engine.playtest.PlaytestService.stop` | JSONが壊れている: Expecting property name enclosed in double quotes（コメント内の2行目） |
| `engine/playtest.py:403` | `engine.playtest.PlaytestService.start` | JSONが壊れている: Expecting property name enclosed in double quotes（コメント内の2行目） |
| `engine/playtest_ui.py:71` | `engine.playtest_ui.playtest` | JSONが壊れている: Expecting property name enclosed in double quotes（コメント内の2行目） |
| `engine/playtest_ui.py:105` | `engine.playtest_ui.start_playtest` | JSONが壊れている: Expecting property name enclosed in double quotes（コメント内の2行目） |
| `engine/playtest_ui.py:147` | `engine.playtest_ui.report_start_result` | JSONが壊れている: Expecting property name enclosed in double quotes（コメント内の2行目） |
| `engine/playtest_ui.py:185` | `engine.playtest_ui.save_and_playtest` | JSONが壊れている: Expecting property name enclosed in double quotes（コメント内の2行目） |
| `engine/playtest_ui.py:214` | `engine.playtest_ui.playtest_running` | JSONが壊れている: Expecting property name enclosed in double quotes（コメント内の2行目） |
| `engine/playtest_ui.py:238` | `engine.playtest_ui.start_stop_playtest` | JSONが壊れている: Expecting property name enclosed in double quotes（コメント内の2行目） |
| `engine/playtest_ui.py:275` | `engine.playtest_ui.report_stop_result` | JSONが壊れている: Expecting property name enclosed in double quotes（コメント内の2行目） |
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
| `engine/project_creator.py:166` | `engine.project_creator.ProjectCreator.create_project` | JSONが壊れている: Expecting property name enclosed in double quotes（コメント内の2行目） |
| `engine/project_creator.py:71` | `engine.project_creator.load_template` | JSONが壊れている: Expecting property name enclosed in double quotes（コメント内の2行目） |
| `engine/project_diagnostics.py:31` | `engine.project_diagnostics.Diagnostic` | コメントが無い |
| `engine/project_diagnostics.py:79` | `engine.project_diagnostics.diagnose_project` | JSONが壊れている: Expecting property name enclosed in double quotes（コメント内の2行目） |
| `engine/project_diagnostics.py:194` | `engine.project_diagnostics.summarize` | JSONが壊れている: Expecting property name enclosed in double quotes（コメント内の2行目） |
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
| `engine/template_dialog.py:37` | `engine.template_dialog.choose_template` | JSONが壊れている: Expecting property name enclosed in double quotes（コメント内の2行目） |
| `engine/template_dialog.py:140` | `engine.template_dialog.describe_destination` | JSONが壊れている: Expecting property name enclosed in double quotes（コメント内の2行目） |
| `engine/ui_theme.py:167` | `engine.ui_theme.readable_text` | コメントが無い |
| `engine/ui_theme.py:184` | `engine.ui_theme.contrast_ratio` | コメントが無い |
| `engine/ui_theme.py:192` | `engine.ui_theme.relative_luminance` | コメントが無い |

