# 評価ログの比較（Python版 / Godot版）

`game.py --evaluation-log` と、Godot版が出す評価ログ（どちらも1行1JSONのJSONL）を、**形と範囲**の面で比べる。座標や行動の値そのものは比べない。Python標準の乱数とGodotの乱数は同じseedでも一致しない（#54で要求しない）ため、同じ値になることを期待すると常に失敗する。

```bash
python tools/evaluation_compare/script/compare.py --python-log tmp/evaluation/runtime.jsonl --godot-log tmp/evaluation/godot.jsonl
python tools/evaluation_compare/script/compare.py --python-log a.jsonl --godot-log b.jsonl --json
```

## 判定

| 分類 | 内容 | 結果 |
| --- | --- | --- |
| 契約違反 | 必須項目の欠け、座標が数値でない、`frame` が増えない、キャラクター名や配置物IDの集合が違う | 終了コード1 |
| 情報 | 片方だけにある項目（`turning`・`conversation` など）、片方だけの行動名 | 表示のみ。違反にしない |
| 入力エラー | 読めない・空・JSONでない・`frame` `ghosts` `objects` が無い | 終了コード2（行番号つき） |

必須項目: ghost は `name x y vx vy facing action`、object は `id tag x y visible glowing`。

## 使い方の注意

- 「互換」は、同じ形式で読めることだけを意味する。挙動が同じという意味ではない。
- Godot 版のログは `python engine_app.py --playtest-godot --headless --test-frames 60 --seed 12345 --evaluation-log tmp/evaluation/godot.jsonl` で出せる（エンジンCLIが Godot の起動引数へ渡す）。
- `scripts/evaluate_project.py --require-godot`（Work CI）は、Godot のログを実際に作り、Python のログと比べる（`Godot evaluation log` と `evaluation log comparison`）。Godot が無い環境の通常の評価では実行しない。
