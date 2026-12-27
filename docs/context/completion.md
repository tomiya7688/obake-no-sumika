# Issue #22 完了条件の判定（LLM向けコンテキスト削減基盤）

## 要約

- 目的: Issue #22 の完了条件6項目を、実行コマンドの結果で判定する。
- 状態: 判定済み。6項目のうち4項目は満たし、2項目は一部（未達の範囲は残りに記載）。
- 最終確認日: 2026-12-27（作業ブランチ `issue/22-criteria`、コード変更なし）。
- 関連: [最初に読む: 範囲の選択](project.md)、[CUIコマンドシート](cli_commands.md)、[開発ツール](developer_tools.md)、[移植性](portability.md)、[コンテキスト照会](../../tools/context/README.md)。

## 判定表

判定は「満たす」「一部」「未達」の3段階。根拠の欄は実行したコマンドと結果（終了コード・主要値）を示す。

| # | 条件 | 判定 | 根拠（実行コマンドと結果） | 残り |
| --- | --- | --- | --- | --- |
| 1 | 単一機能の修正時に全体を読まなくてよい | 満たす | `tools/context/script/select_files.py --json game.py` は終了コード0で、contexts が `project.md` と `game.md` の2件、tests が1件、`unmapped_files` が空。`engine/main_window.py` は contexts 2件・tests 5件、`godot/scripts/room_geometry.gd` は contexts 3件、いずれも `unmapped_files` 空。 | 読む範囲は責務表の手動登録に依存する。登録漏れは `unmapped_files` で検出する。 |
| 2 | ゲーム・engine・開発者ツールを別コンテキストとして扱える | 満たす | `docs/context/` に `game.md`、`engine.md`、`developer_tools.md`、`godot.md`、`portability.md` があり、`project.md` の表で振り分ける。`select_files.py` の contexts が対象ごとに変わることを上の #1 で確認した。 | なし。 |
| 3 | 変更対象から必要ファイルを機械的に絞れる | 満たす | `tools/context/script/audit.py --scope engine --scope tools --strict --json` は終了コード0、`tracked_file_count` 414、`scope_file_count` 65、`errors` 空、`unmapped_files` 空。`tests/test_context_selection.py` を含む `unittest` の対象テストは成功。 | related・tests の一覧は手動登録。新規ファイルは `git add` してから `audit.py` で確認する。 |
| 4 | 他チャット等の変更を圧縮して取得できる | 満たす | `tools/context/script/snapshot.py --base origin/work --limit 20 --commits 8 --json` は終了コード0。`snapshot.py --repo E:/projects/worktrees/issue-10-eat/obake_no_sumika --limit 3 --json` は終了コード0で、別worktreeの branch `issue/10-eat` を返した。`tools/diff_summary/script/summarize.py --base HEAD~1 --head HEAD --max-files 3 --json` は終了コード0、`file_count` 3、`omitted_files` 0。 | 本文や関数単位の差分は出さない設計。関数単位の要約は `summarize.py` の範囲。 |
| 5 | CUIコマンド仕様を読むだけで主要な操作ができる | 一部 | 照会・検証・実行は [CUIコマンドシート](cli_commands.md) のコマンドで実行できた。`engine_app.py --describe` と `--validate`（出力 `OK: おばけの住処 / editors=3 / content=7`）、special版の `--describe` と `--validate`、`game.py --test-frames 60 --seed 12345 --screenshot tmp/evaluation/scene.png`、special版 `game.py --validate`、`check_ruff.py --json`、`format_changed.py --check`、`report.py --json`、`character_info.py --list` と `--id maru --field ...` は全て終了コード0。`engine_app.py --playtest-godot --godot-bin <console exe> --headless --test-frames 900 --seed 12345` は終了コード0で `GODOT_SMOKE_OK frames=900 ghosts=2`。`inventory.py --json` は終了コード1で、分類表の再分類が必要という意味の結果（仕様どおり）。 | プロジェクトの新規作成やエディターでの編集はCUIがなくGUI操作が必要（設計上の範囲外として文書化済み）。Godot実行は `GODOT_BIN` か `--godot-bin` に実体のexeを指定する必要がある。 |
| 6 | Python/Godot/Unity間でコードを横断せず、共通仕様から移植・検証できる | 一部 | `spec/`（`*.md` と `*_cases.json`）を正本とし、`tests/test_portable_*_contract.py` 9件と `tests/test_godot_runtime.py` を GODOT_BIN 指定で実行した結果は `Ran 55 tests` の `OK (skipped=1)`、終了コード0。Python版とGodot版の両方が共通仕様で検証される。 | Unity版は未作成（`portability.md` に明記）。Unityの移植・検証は未達。 |

## 文書の修正（この作業で直した内容）

- `cli_commands.md` の `character_info.py` の項目一覧に、実装の `FIELDS` にある `id` を追加した。
- 他の参照（`docs/context/*.md` のリンク、バッククォート内のパス）は、`tests` 側の確認で存在しないものはなかった。`inventory.py`、`snapshot.py`、`select_files.py` の裸の名前、`tmp/evaluation/runtime.jsonl`（生成物）、`.godot/`（生成物）は実在しない相対パスではなく、名前または生成物の説明として扱った。

## 検証の境界

- 作業は `E:/projects/worktrees/issue-22-criteria/obake_no_sumika` の worktree で行った。この worktree には `.venv` がないため、コマンドは Python 3.14 のシステム環境で実行した（`pygame-ce 2.5.8`）。
- Godot 4.7.2 は `E:/program_files/soft/game_engine/Godot_v4.7.2-stable_win64.exe/` の下にあるディレクトリ形式のパスを指定して実行した。PATH の既存エントリはディレクトリのため、そのままでは `--godot-bin` が通らない（環境の問題で、文書の誤りではない）。
- 全体の `unittest discover` と `scripts/evaluate_project.py` の結果は、下の「完了確認」欄のとおりです。
- 実機のGUI操作（対話UIの見た目と操作）は未確認。

## 完了確認

| 確認 | 実行コマンド | 結果 |
| --- | --- | --- |
| 全体単体テスト | `python -m unittest discover -v -s tests`（`GODOT_BIN` を空にして実行） | 522件中16件がエラー。空の `GODOT_BIN` による読み込み失敗などで、下の再実行ですべて成功 |
| 失敗分の再実行 | `GODOT_BIN` に console 版 exe、`PYTHONUTF8=1` を指定して、失敗した13モジュールを実行 | 104件成功（スキップ2件）、終了コード0 |
| 全体評価 | `python scripts/evaluate_project.py`（システムの Python 3.14） | 終了コード1（単体テストの失敗）。手元の性能比較でも game が基準超過（+40%）。CI の性能ジョブは PR で確認する |
| 責務表の監査 | `python tools/context/script/audit.py --scope engine --scope tools --strict --json` | 終了コード0、errors 0、unmapped 0 |

## 残り

- 条件5: 新規作成・編集のCUI化は未実装（GUI操作のまま）。
- 条件6: Unity版が未作成のため、Unityの移植・検証は未達。
