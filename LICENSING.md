# ライセンスの範囲

このリポジトリには、2種類のライセンスがあります。どのファイルがどちらに当たるかを、この文書で定めます。

| 種類 | 対象 | 本文 |
| --- | --- | --- |
| Apache License 2.0 | ツール・エンジン（開発者ツール、データ形式、テスト、ビルド・検査の仕組み） | [LICENSE](LICENSE) |
| ゲーム本体の利用条件 | ゲーム本体（プログラム、素材、会話、部屋、プロジェクトデータ） | [LICENSE.md](LICENSE.md) |

## Apache License 2.0 の対象

- `engine/`、`engine_app.py`
- エディター: `character_editor.py`、`conversation_editor.py`、`object_editor.py`
- 起動スクリプト: `run_engine.bat`、`run_editor.bat`、`run_object_editor.bat`、`run_manual_check.bat`
- `tools/`、`spec/`、`templates/`、`scripts/`、`tests/`
- 開発用の設定と文書: `AGENTS.md`、`CLAUDE.md`、`requirements.txt`、`ruff.toml`、`mypy.ini`

## ゲーム本体の利用条件の対象

- ゲームの実装: `godot/`、`game.py`、`run_game.bat`、`run_godot.bat`
- ゲームの素材と内容: `assets/`、`objects/`、`projects/`、`preview.png`
  - ゲームデータ: `characters.json`、`conversations.json`、`events.json`、`game_content.json`、`room.json`、
    `placed_objects.json`、`engine_project.json`
- ゲームの文書: `README.md`、`CHANGELOG.md`、`RELEASE_NOTES.md`、`VERSION`、`key_info.md`、`docs/`

## 分類の順序

- 例外: `godot/fonts/` の同梱フォントは第三者（原著作者）の SIL Open Font License 1.1 に従います。下の順序より優先し、条件は `godot/fonts/OFL.txt` に従います。

1. ライセンス文書（`LICENSE`、`LICENSE.md`、`LICENSING.md`）は、分類の対象外です。
2. 次に、上の Apache License 2.0 の一覧に当たるファイルは Apache License 2.0 とします。
3. 残りのファイル（ゲーム本体の一覧に当たるもの、および一覧にないもの）は、ゲーム本体の利用条件とします。
   一覧にないファイルを既定でゲーム本体とするのは、権利を広げない安全側の既定値です。
   開発用のファイルを追加するときは、Apache の一覧に追記してください。

## 注意

- 1つのファイルは、1つの条件だけに属します。ツールがゲーム素材を読み込んで使う場合も、素材は、ゲーム本体の利用条件に従います。
- 著作権表示は、新しく書く文書から Tomiya に統一します。
- この文書は権利の整理であり、法的な助言ではありません。製品版の公開前に、専門家の確認を受けることを推奨します。
