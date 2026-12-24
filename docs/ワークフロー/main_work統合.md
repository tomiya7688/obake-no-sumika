# mainとworkの統合計画

[Issue #86](https://github.com/tomiya7688/obake-no-sumika/issues/86)の棚卸し案。main固有の改善とworkのGodot実装・共有契約を両方残し、段階的に統合する。通常の1回分の開発は[ワークフロー](ワークフロー.md)に従う。mainへの反映はリリースではなく、実装を実装済みにするための通常の統合である（Work CIが通ったあとに行う）。タグ・バージョン・GitHub Releaseの作成と公開だけが、本人のリリース承認後になる。

## 比較対象と確認コマンド

2026-10-17に取得したmain `43c02c7`、work `80b4f48`、共通祖先 `6d6643c` を初回の基準とする。この時点ではworkのみ68コミット、mainのみ23コミット。完全なSHAと23件の対応先は [main_work_inventory.json](../../tools/repo_sync/main_work_inventory.json) が正本。

```powershell
git fetch origin
.\.venv\Scripts\python.exe tools/repo_sync/script/inventory.py
.\.venv\Scripts\python.exe tools/repo_sync/script/inventory.py --json
```

検査は追跡refを読み、fetch・merge・cherry-pick・checkout・ファイル更新を行わない。`consistent` はコミット集合と分類の対応が一致する意味であり、取り込み完了や意味的な同等性の保証ではない。mainの更新、比較基準からのwork巻き戻し、共通祖先の変更、未分類・余剰コミットがあれば `needs_refresh` と終了コード1を返す。入力不正・履歴不足は2。workが通常の開発で先へ進むだけなら再分類は不要。

shallow cloneや追跡refがない環境では必要な履歴を別途取得する。Work CIは一時Git fixtureで検査処理をテストするが、本番リポジトリの全履歴監査はこのコマンドで行う。

## main固有の変更と取り扱い

分類値は `port`（workへ選択的に取り込む）、`replaced`（該当目的は対応済み）、`reference_only`（Python参照版の範囲に残す）、`obsolete`（明示的に不要と判断）の4種。今回、不要として捨てる変更はない。複数目的を持つコミットは複数グループへ割り当てる。

| 意味単位 | 分類 | 対応方針 |
| --- | --- | --- |
| AI向けルーター・探索停止・詳細契約分離 | port | 5コミットの方針を短い `AGENTS.md`・既存 `docs/context/`・詳細契約へ適応。ロードマップ毎回全文確認とGodot必須評価は維持 |
| stage済み・未stageの上限付きsnapshot | port | 2コミットの機能を `tools/context/script/snapshot.py` へ適応。未追跡・省略件数・非破壊性も検証し、元の履歴統合とは分ける |
| PR #23のmerge記録 | replaced | 構成7コミットを別途分類済み。追加パッチとして重ねず、統合候補で履歴は保持 |
| 初期CIとrunner.temp参照修正 | replaced | 2コミットの基本評価目的はPR #87で対応。後続の品質・型・性能ゲート全体を置換したわけではない |
| ライセンス境界とMIT本文 | port | mainとworkの現行文言の違いを残して所有者確認。今回ライセンス変更はしない |
| Ruff lint/formatとUPD | port | lint設定と違反0必須ゲートを適応。一時baselineは空になり診断追加も拒否。format・UPDは未移植。古い全ファイルで上書きしない |
| 品質チェッカーのlatest-first方針 | port | Ruffのみ最新版導入と版の報告を適応。他のチェッカー/POLICY全体は未移植。GodotやActionの固定とは別の対象として扱う |
| Python共有エンジンの絶対性能・base/head回帰 | port | 編集ツールにも残るPythonエンジンを同じrunner条件で再計測して適応 |
| game.pyの性能計測・閾値 | reference_only | 同じ2コミット内でもPythonゲームの計測は参照版レーン。Godotの測定結果に読み替えない |
| Mypy基準と型境界・fixture改善 | port | work側でMypyを `python -m mypy --platform linux .` の直接実行に変更し、エラー0件を必須とした。mainの基準36件は引き継がない（Issue #39） |
| かどか・まるの新画像 | port | mainは192×192、workは1152×1152で別のblob。表示身長・透過・向きを確認して共有素材として取り込む |
| nearest拡縮とREADME | port | Pythonはsmoothscale、GodotはLANCZOSの箇所が残る。対応済みと扱わず、実描画と説明を揃える |

元のファイル、work側の対象、個別の検証条件はJSONの `groups` に記録する。分類 `port` は取り込み方針であり、それだけで全体の完了を表さない。個別機能の実装状況は対応方針・以下の進捗とIssue/PRで確認する。

### workへの個別適応: コンテキスト方針

`AGENTS.md` を短い入口とし、移動前（work `9225f87`）のRequired roadmap以降の契約本文を `docs/ai-development-contract.md` に完全一致で保持した。既存の `docs/context/project.md` にGoal / Required / Acceptance / Working setが揃った時の探索停止・不足時の再開・原典確認を追加し、Python/Godot両方の領域文書から詳細契約へ辿れるようにした。

mainの第二索引 `AI_CONTEXT.md` / `docs/context-routing.md` は追加しない。ロードマップの部分読み、対象テストだけで終了する旧方針、Python専用の読込順は採用しない。ロードマップ毎回全文確認・最新Issue・リモート取得・全体評価・Godot必須CI・必要な実画面・本人のリリース承認を維持し、`tests/test_context_policy.py` と責務表で退行を検出する。これは意味的な適応であり、元の5コミットを履歴統合した意味ではない。

### workへの個別適応: 上限付きsnapshot

`tools/context/script/snapshot.py --base origin/work --json` で未stage/stage済み・未追跡・履歴を本文なしで照会できる。各一覧の上限・省略件数、分岐時のmerge-base比較、エラー終了、Git index/HEAD/ref/ユーザーファイルの非破壊性をfixtureで検証する。操作と出力仕様は [tools/context/README.md](../../tools/context/README.md)。mainの元コミットをmerge/cherry-pickしたわけではなく、23件の履歴分類と他グループの移植は継続する。

### workへの個別適応: Ruff lint

main由来の `ruff.toml` とlintゲートを適応した。導入時67件の既存import診断（I001: 59 / E402: 8）から段階的に0件へ削減し、空baselineへの診断追加も拒否する。実行失敗や設定不正は成功扱いしない。最新版を導入して実行版を表示する方針はRuffのみ先行し、format・UPD・性能およびPOLICY全体は未移植（Mypyは直接実行で移植済み）。詳細は [品質ゲート](../../tools/quality/README.md)。元コミットの履歴統合、main反映、保護設定変更は行わない。

PR #95でI001の59件を整理し、残るE402の8件は6 CLI入口のパス準備と定数配置の整理で解消した。パスはimport前にファイル基準で準備し、cwd/PYTHONPATHに依存しない直接起動と公開定数を隔離プロセスで検証する。CIチェック名は互換性のため維持。formatゲートやパッケージ化は別単位とする。

## 2026-12-01 の統合結果（PR #158）

mainの変更をworkへ取り込んだ（`git merge`、強制pushなし）。競合はworkを正本として解決し、一括のours/theirsは使わず、ファイルごとに判断した。mainへの反映・タグ・公開は行っていない（本人の承認待ち）。

| 項目 | 結果 |
| --- | --- |
| 配布zipの再現可能な生成、SHA-256、Artifact Attestation（#122） | workへ取り込み。`tools/release/`、`.github/workflows/release-artifacts.yml`、[配布物の検証手順](../配布物の検証手順.md)。mainでの手動実行は全ステップ成功。workでの実行は未確認 |
| 新規プロジェクトのテンプレート方式（#13） | workの `ProjectCreator`・`ui_theme` に合わせて再適用。mainの版そのものは取り込んでいない |
| mainの品質・性能ツール（mypy基準、performance） | ファイルは取り込み済み。Mypy は `Mypy baseline` ジョブ（名前は互換のため維持）で `python -m mypy --platform linux .` を直接実行しエラー0件を必須とする、性能は `Python runtime performance` ジョブとして Work CI に接続（共有エンジンは絶対上限とPRのbase比較、Pythonゲームは参照版の指標） |
| Tkエディターの崩れ修正・黒基調テーマ（#131〜#133） | mainで重ねて作った分は採用せず、workの実装を維持 |
| `AI_CONTEXT.md`、`docs/context-routing.md`、mainの `ci.yml` | 採用しない（上記の方針と、work側の `tools/context/`・`work-ci.yml` に適応済みのため） |
| `LICENSE.md`・`LICENSES/` | workのまま。ライセンスは所有者確認の別単位 |
| かどか・まるの画像（mainは192×192、workは1152×1152） | 2026-12-01の統合ではmainの192×192を元のファイル名のまま採用した。2026-12-11の本人の指示で、2枚のファイル名を入れ替えて使う。手のある絵が `assets/kadoka.png`、手のない絵が `assets/maru.png` で、#10の設定と `carry_style`、`native_facing` の向きに一致する。mainから画像を取り込み直す時は、この対応を保つ |

棚卸しの旧データ（2026-10-17、23コミット）は [history/main_work_inventory_2026-10-17.json](../../tools/repo_sync/history/main_work_inventory_2026-10-17.json) に残した。統合後にmainだけに残るコミットは `main_work_inventory.json` に分類している。

## 段階的な統合順序

```mermaid
flowchart LR
  A[棚卸し更新] --> B[workへ小さなPR]
  B --> C[main起点の統合候補]
  C --> D[全体評価とWork CI]
  D --> F[main反映]
  F --> G[リリースの判断（タグ・公開）]
```

1. **棚卸し**：上記コマンドと元の差分で分類を確認する。取得したrefが変わったら、古い一覧を前提に進めない。
2. **work側の小さなPR**：コンテキスト機能、品質/型、性能、素材/拡縮を独立に適応する。既存のGodot必須CI・共有ケース・通常版とspecialの分離を毎回維持する。ライセンス境界は所有者確認を伴う別単位とする。
3. **統合候補**：更新したmainを起点とする専用候補ブランチへ、検証済みworkを統合する。CIやライセンスを含む競合を一覧と照合して解消し、一括のours/theirs選択で捨てない。候補の作成・検証とmainへの反映は、同じPRで行ってよい（mainへのPRにも、同じWork CIが動く）。
4. **候補の受入確認**：下表を満たし、root README・release文書・起動入口をその候補の構成へ揃える。現在のPython GUI既定起動とGodot CLIの区別を、未実装のGodot既定起動として書き換えない。
5. **mainへの反映とリリースの分離**：mainへの反映は、Work CIが通ったあとに行う通常の統合で、リリースではない。バージョン・タグ・GitHub Releaseの作成と公開だけが、Kadoka本人のリリース確認を必要とする。

## 統合候補の受入条件

| 範囲 | 必要な確認 |
| --- | --- |
| 共有入力・Godot | `scripts/evaluate_project.py --require-godot --frames 900`、既存shared/portableケース、JSON非破壊確認、strict責務監査 |
| 品質・型 | 移植したRuff/UPDゲートとMypy直接実行の結果。Mypyは実エラー数（0件）を記録する |
| 性能 | mainの絶対閾値と同一runner比較を維持。Pythonゲーム・共有エンジン・Godotの結果を分離 |
| 素材・描画 | 新画像、同身長、前向き移動、宙返り、会話、水浴び、ゲーム機、全画面の実描画と実GUI |
| 文書・権利 | root READMEの現行ランタイム、Python参照版と開発ツールの位置付け、Godot起動手順、ライセンス範囲、VERSION/release文書の整合 |
| 最終確認 | mainへのPRのWork CIの成功。リリース（タグ・公開）の判断は別で、本人の承認を得る |

性能/型ゲートの移植と画像の差し替えは済んでいる。mainへの反映を行い、反映後にIssue #86の完了条件を確認して閉じる。
