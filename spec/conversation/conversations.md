# 会話デッキ読込契約

目的: 言語実装が `conversations.json` を同じ規則で正規化するための共通契約です。状態: Python版（`engine/conversation_repository.py`）が参照実装です。Godot版（`godot/scripts/conversation_deck.gd`）とも共有ケースで照合していますが、設計が違うため、下の「Godot版との差」のとおり一致しない箇所があります。関連: [共通ケース](conversations_cases.json)、[移植・配布時の共有契約](../../docs/context/portability.md)。

## 入力と文脈

ファイルの最上位は会話の配列です。各会話は `weight`（数値）と `steps`（段階の配列）を持つオブジェクトです。検証には3つの許可IDの集合が必要で、プロジェクト側が与えます。

| 集合 | 使う段階 |
| --- | --- |
| `speaker_ids` | `say` の `speaker` |
| `actor_ids` | `move` / `take` / `put` の `actor` |
| `event_ids` | `event` の `event` |

## 段階の正規化

| `type` | 必須 | 正規化結果 |
| --- | --- | --- |
| `say`（省略時） | `speaker` が許可ID、`text` が空白除去後に非空 | `text` の連続空白を1つにまとめる。`speaker` 省略時は先頭の許可ID |
| `move` / `take` / `put` | `actor` が許可ID、`tag` が前後空白除去後に非空 | `tag` は前後空白を除去。`actor` 省略時は先頭の許可ID |
| `event` | `event` が許可ID | そのまま |

上記以外の `type`、非オブジェクト、必須を満たさない段階は不正です。

## 会話の正規化

1. `steps` が配列ならそれを使う。配列でなければ旧形式として、`speaker_ids` の順に「キー=話者ID、値=台詞」を `say` 段階にし、最後に有効な `event` キーがあれば `event` 段階を加える。
2. `weight` は省略時1。数値（真偽値は不可）で、1未満は1、999超は999に制限（クランプ）する。端数の丸めはしない。保存時、整数値の浮動小数は整数で書く（2.0→2）。
3. 旧形式（`steps` が配列でない会話）は、寛容読込でも厳密検証でも同じ手順1で段階を作り、有効な段階が残れば受理する。
4. 正規化後の段階が0件の会話は不正です。

## 寛容読込と厳密検証

| 場面 | 不正な段階・会話の扱い |
| --- | --- |
| 読込（ゲーム実行時） | 不正な段階は捨てる。段階が残らない会話は捨てる。`weight` が数値でなければ1。ファイルが読めない・JSONでない・最上位が配列でないなら会話0件 |
| 厳密検証（エディター保存） | 不正な段階・会話・非数値の `weight` はすべて拒否する。会話が0件でも拒否する |

## 言語非依存のテストケース

[conversations_cases.json](conversations_cases.json) に、許可ID、入力、期待する正規化結果（寛容読込）と厳密検証の可否を置きます。Pythonは `tests/test_portable_conversation_contract.py` で検証します。対象外（未保証）: 巨大数・NaN・無限大の `weight`、文字列でない `text` / `tag` / ID（実装は文字列化して検証するが、他言語に同じ変換を要求しない。共有ケースにも含めない）。

## Godot版との差

Godot版は、ゲーム実行時に「部分実行しない」ことを優先し、最初の不正でデッキ全体を拒否します（不正な段階だけを捨てる寛容読込はしません）。許可IDも持たず、話者・行為者は `kadoka` / `maru`（行為者は `both` も可）に固定です。共有ケース11件に実際のGodotを当てた結果は次のとおりです（`tests/test_portable_conversation_contract.py` の `GodotConversationContractTests` が実Godotで確認する）。

| 区分 | 共有ケース | Godot版の結果 |
| --- | --- | --- |
| 一致（厳密検証が拒否する入力を拒否） | `invalid_weight_tolerated_but_strict_rejected` `invalid_steps_dropped` `conversation_without_valid_steps_dropped` `legacy_without_speech_dropped` `top_level_not_array` | デッキ全体を拒否 |
| 差 | `empty_array` | 拒否せず、カード0件として受け入れる（契約の厳密検証は拒否） |
| 差 | `say_defaults_and_whitespace` | 空白の整理は一致。`speaker` 省略時は先頭の許可IDではなく固定の `kadoka` |
| 差 | `all_step_types` `legacy_format_accepted_in_both_modes` | `rain` はGodotに未実装のイベントなので、会話カードごと除外（スキップ数1）。実装済みの `water_bath` に置き換えると、`say`・`move`・`take`・`put`・`event` の正規化（タグの整形、`weight`）は一致する |
| 差 | `weight_clamped` | 範囲外の `weight` は丸めずにデッキ全体を拒否（契約は1〜999に制限） |
| 差 | `legacy_invalid_event_ignored_but_valid_speech_kept` | 旧形式の不明なイベントを無視せず、不明なイベントIDとして拒否 |

さらに、`actor` 省略時の既定は固定の `kadoka`（契約は先頭の許可ID）、旧形式の話者の順は `kadoka` → `maru` 固定（契約は `speaker_ids` の順）です。実プロジェクトの許可IDの順が `kadoka`, `maru` であれば、この2点は同じ結果になります。

これらの差を解消するか（Godotに許可IDを渡す、寛容読込を足すなど）は、実行時の安全性に関わる設計の判断なので、この文書では差の明示にとどめます。
