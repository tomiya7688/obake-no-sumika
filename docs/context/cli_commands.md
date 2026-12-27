# LLM向けCUIコマンドシート

PowerShellでリポジトリのルートから実行する。Pythonはこのプロジェクトの `.\.venv\Scripts\python.exe` を使う。下記のコマンドは対話UIの起動を除き、終了コード `0` が成功、非 `0` が失敗を表す。

## まず構成を調べる（GUI不要）

```powershell
.\.venv\Scripts\python.exe engine_app.py --describe
.\.venv\Scripts\python.exe engine_app.py --validate
.\.venv\Scripts\python.exe engine_app.py --project projects/obakeno_sumika_special/engine_project.json --describe
.\.venv\Scripts\python.exe engine_app.py --project projects/obakeno_sumika_special/engine_project.json --validate
```

出力形式・書き換えなし・スクリプト非実行の契約は言語共通の [spec/command/engine_cli.md](../../spec/command/engine_cli.md) が正本（`--validate` は1行 `OK: <name> / editors=<n> / content=<n>`）。

`--describe` は名前、project_type、ゲーム入口、利用可能なエディターIDとスクリプト、コンテンツ名とパスをJSONで返す。パスは指定したプロジェクトのルートからの相対パス。`--validate` はマニフェストと参照パスの検証であり、全コンテンツの意味検証ではない。`--project` には対象の `engine_project.json` を渡す。

## 必要なキャラクター設定だけ取得する

```powershell
.\.venv\Scripts\python.exe tools/context/script/character_info.py --list
.\.venv\Scripts\python.exe tools/context/script/character_info.py --id maru --field personality --field behavior_weights
```

`--list` はIDと表示名だけ、`--id` は指定した1匹の設定をJSONで返す。`--field` を繰り返すとその項目とIDだけを返す。省略時は1匹の全設定。項目は `id`、`display_name`、`image`、`start_position`、`display_height`、`personality`、`native_facing`、`bubble_y_offset`、`behavior_weights`。`personality` は速度倍率で、`behavior_weights` は設定済みの重み（AI側の未指定行動の既定値は含まない）。`--project` で別マニフェストを指定でき、共通リポジトリで設定を検証する。キャラクター設定のないプロジェクトはエラーになる。

## 変更箇所を絞り、確認する

```powershell
.\.venv\Scripts\python.exe tools/context/script/select_files.py --json game.py
.\.venv\Scripts\python.exe tools/context/script/snapshot.py --base origin/work --limit 20 --commits 8 --json
.\.venv\Scripts\python.exe tools/repo_sync/script/report.py --fetch --json
.\.venv\Scripts\python.exe tools/repo_sync/script/inventory.py --json
.\.venv\Scripts\python.exe -m pip install --upgrade -r tools/quality/requirements.txt
.\.venv\Scripts\python.exe tools/quality/script/check_ruff.py --json
.\.venv\Scripts\python.exe tools/quality/script/format_changed.py --staged
.\.venv\Scripts\python.exe tools/quality/script/format_changed.py --staged --check
.\.venv\Scripts\python.exe tools/quality/script/format_changed.py --base origin/work --check
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe scripts/evaluate_project.py
```

選択ツールには変更したリポジトリ相対パスを複数渡せる。未登録パスは `unmapped_files` に出る。全体評価は構文、単体テスト、エンジン、通常版の短い起動、実行ログ、special版を確認し、`tmp/evaluation/runtime.jsonl` を更新する。フレーム数を変える場合は `scripts/evaluate_project.py --frames 60`。

Ruffは全体評価とは別の必須lint確認で、選択ルールの違反0を要求する。診断ありは1、チェッカー未導入・設定不正・空でないbaseline等は2。全体単体テストにもRuffが必要。更新方針と空baselineの運用は [品質ゲート](../../tools/quality/README.md)。通常開発の全体評価は `GODOT_BIN` を設定し `scripts/evaluate_project.py --require-godot --frames 900` を使う。

`inventory.py` は更新済みの追跡refと[main/workの分類表](../../tools/repo_sync/main_work_inventory.json)を照合する。fetchや取り込みはしない。一致は0、再分類が必要なら1、不正入力/履歴不足は2。`consistent` は分類の網羅性だけを表し、実装済み・リリース承認済みではない。手順は[統合計画](../ワークフロー/main_work統合.md)。

`snapshot.py` は未stage/stage済み・未追跡の名前と差分量、コミット件名を上限付きで返し、ファイル本文は出さない。`--limit` は各ファイル一覧、`--commits` は各履歴の上限。`--base` のファイル比較はmerge-base→HEAD、履歴はbase..HEAD。省略件数も表示する。fetch/index更新は行わない。詳細は [tools/context/README.md](../../tools/context/README.md)。

## ゲームの短い起動・記録（GUI不要）

```powershell
$env:SDL_VIDEODRIVER="dummy"
$env:SDL_AUDIODRIVER="dummy"
.\.venv\Scripts\python.exe game.py --test-frames 60 --seed 12345
.\.venv\Scripts\python.exe game.py --test-frames 60 --seed 12345 --screenshot tmp/evaluation/scene.png
.\.venv\Scripts\python.exe projects/obakeno_sumika_special/game.py --validate
```

`--test-frames` で自動終了する。`--screenshot` は最後のフレームを保存するが、ダミー画面での確認は人間の実画面確認の代わりにならない。実際に遊ぶ時はダミー画面の環境変数を外す。

## 統合CLIからGodot版をプレイテスト

```powershell
$env:GODOT_BIN="C:\path\Godot_win64_console.exe"
.\.venv\Scripts\python.exe engine_app.py --playtest-godot
.\.venv\Scripts\python.exe engine_app.py --playtest-godot --headless --test-frames 900 --seed 12345
```

`--project <通常版フォルダー/engine_project.json>` を加えると、そのプロジェクトで編集した共有JSON/PNGを読む。Pythonゲームを実行したりデータをGodot用にコピーしたりしない。専用のruntimeはこのリポジトリの `godot/` を使う。現在は通常版のかどか・まる用で、special版や汎用Starterは未対応。別名のマニフェストは同じフォルダーの別データへ黙って置換せず拒否する。

実行ファイルは `--godot-bin <フルパス>` > `GODOT_BIN` > PATHのgodot/godot4。明示したパスが無効なら別の実行ファイルへ切り替えない。Godot 4のバージョン確認は10秒以内。CLIはゲーム終了まで待ち、標準出力/エラーと終了コードを引き継ぐ。不正データや起動失敗を成功表示にしない。

`--test-frames` は正の整数で、固定delta 1/60秒の指定フレーム数で終了する。`--headless` は `--test-frames` 必須。`--seed` は符号付き64bit整数。`--evaluation-log <出力先>` はGodotの評価ログ（JSONL）を指定の場所へ書かせる。相対パスは絶対パスに直してから渡し、親フォルダーが無い・フォルダーを指す場合はGodotを起動する前にエラーにする（親フォルダーは作らない）。Pythonのログとの比較は `tools/evaluation_compare/` を使う。これらのGodot用オプションを `--validate` やGUI起動などへ付けるとエラーにする。既存GUIの「ゲームを実行」はPython版で、Python子プロセスの監視は実装済み。GUIの「ゲームを実行（Godot）」ボタンは別に用意している。

子プロセスと永続ログが必要な開発者は `ProcessLauncher.launch_godot()` を使う。事前準備は同期（probeのみ10秒上限）、ゲーム完了は待たず、`poll()` / `log_tail()` で終了コードとログを取得できる。重い準備を分離するAPIは `prepare_godot_async()` → Future → `launch_prepared_godot()`。準備結果を明示的に起動へ渡すまでゲームは始まらない。GUIボタン/ポーリングへの接続はまだなので、例とキャンセル・時間差の境界は [Godot起動API](../GDScript移行機能説明書.md#godotの子プロセス起動api) を読む。

## 対話UI（実画面が必要）

```powershell
Remove-Item Env:SDL_VIDEODRIVER -ErrorAction SilentlyContinue
Remove-Item Env:SDL_AUDIODRIVER -ErrorAction SilentlyContinue
.\.venv\Scripts\python.exe engine_app.py
.\.venv\Scripts\python.exe game.py
.\.venv\Scripts\python.exe character_editor.py
.\.venv\Scripts\python.exe conversation_editor.py
.\.venv\Scripts\python.exe object_editor.py
```

統合エンジンのUIからはゲーム、マニフェスト登録済みエディター、別プロジェクトの選択、新規プロジェクトの作成ができる。現時点でCUIにあるのは構成表示・検証・通常版の実行と自動評価であり、GUIでの新規作成や編集をCUIで実行するコマンドはまだない。JSONを直接変更する場合は各リポジトリの検証条件と編集可能性を守る。
