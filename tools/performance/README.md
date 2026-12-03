# Runtime Performance Checker

`check_runtime.py` は、エンジン側とゲーム側の実行速度を CI で常時確認するためのチェッカーです。アプリ本体へ計測処理を常駐させません。

## Engine

以下を1つのプロジェクト読込パイプラインとして反復計測します。

- Room / Event / Placement / Character / Conversation の読込と検証
- Event と Placement tag の整合確認
- `RoomRenderer` による背景生成

ウォームアップ後の中央値と最悪 run の両方を判定します。

## Game

`game.py --test-frames` を SDL dummy driver で実行します。

`--test-frames` では通常プレイ時の `clock.tick(FPS)` 待機を行わないため、更新・描画・display flip を含むフレーム処理を可能な限り高速に回して計測できます。表示される FPS は実画面のFPSではなく、無制限実行時の処理能力換算値です。

## Absolute thresholds

絶対閾値は `thresholds.json` に置きます。

初回 Windows GitHub-hosted runner の実測:

- Engine: median 8.31 ms / worst 11.18 ms
- Game: median 1.589 ms/frame / worst 2.029 ms/frame

絶対ゲート:

- Engine: median <= 25 ms / worst <= 60 ms
- Game: median <= 4 ms/frame / worst <= 8 ms/frame

CI環境の揺れを許容しつつ、数倍級の明確な性能劣化を検出するための値です。ゲーム規模の増加など正当な理由で基準を変更する場合は、新しい実測値を確認して更新します。単にCIを通すためだけに閾値を緩めないでください。

## PR regression gate

Pull Request では、base commit を同じ GitHub-hosted runner の一時 worktree に展開し、base と head を同一マシン条件で連続計測します。`compare_runtime.py` が中央値を比較し、絶対閾値より小さい段階の性能回帰も検出します。

許容値は割合だけではなく、短時間ベンチマークの揺れを考慮した noise floor と組み合わせます。

- Engine: base median + max(35%, 3 ms)
- Game: base median + max(35%, 0.5 ms/frame)

この範囲を超えて head が遅くなった場合は CI を失敗させます。worst run は揺れが大きいため base 比判定には使わず、既存の絶対 worst 上限で監視します。

性能悪化に正当な理由がある場合でも、まず原因を確認してください。ゲーム内容の増加などで恒常的なコスト増加が必要な場合だけ、新しい実測値と理由を残して基準を更新します。

## Local run

```bash
python tools/performance/check_runtime.py
python tools/performance/check_runtime.py --only engine
python tools/performance/check_runtime.py --only game
```

base/head の JSON がある場合は次のように比較できます。

```bash
python tools/performance/compare_runtime.py \
  --base-engine base-engine.json \
  --head-engine head-engine.json \
  --base-game base-game.json \
  --head-game head-game.json
```

計測結果は標準出力と指定した JSON に出力されます。

## Work CI での位置づけ（work ブランチ）

`Python runtime performance (Python 3.10)` ジョブとして Work CI に接続している（Ubuntu の GitHub-hosted runner）。

- **共有エンジン**: 編集ツールにも残る Python の共有エンジンの読込・背景生成を、絶対上限で確認する。
- **Python ゲーム（参照実装）**: `game.py --test-frames` の結果は参照版の指標であり、Godot 版の性能として読み替えない。Godot の測定は別。
- **PRの回帰判定**: PRのbaseコミットを同じrunnerの一時worktreeに展開し、base と head を連続計測して `compare_runtime.py` で比べる。baseにチェッカーが無い最初のPRだけは、比較対象がないため理由を表示して省く。
- 絶対上限は Windows の runner での実測を元にした値。Ubuntu の GitHub-hosted runner での初回の実測（2026-12-01、Work CI）: Engine median 7.17 ms / worst 7.83 ms、Game median 2.014 ms/frame / worst 2.173 ms/frame。どちらも上限に収まるため、上限は変更していない。単にCIを通すために閾値を緩めない。
