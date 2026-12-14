# イベント目録の読込契約

目的: 言語実装が `events.json`（会話から選ばれるイベントの目録）を同じ規則で読み込むための共通契約です。状態: Python版（`engine/event_repository.py`）が参照実装で、Godot版（`godot/scripts/event_catalog.gd`）とも共有ケースで照合し、全ケース一致しています。関連: [共通ケース](events_cases.json)、[移植・配布時の共有契約](../../docs/context/portability.md)。

## 入力

最上位は `schema_version`（数値の1）と `events`（空でない配列）を持つオブジェクトです。真偽値や文字列の `schema_version` は、1に見えても不正です。

各イベントはオブジェクトで、次の項目を持ちます。

| 項目 | 必須 | 規則 |
| --- | --- | --- |
| `id` | はい | 文字列。前後の空白を除いて空でないこと。空白を除いた結果が同じものは重複として拒否。文字列でなければ拒否 |
| `label` | はい | 文字列。前後の空白を除いて空でないこと。文字列でなければ拒否 |
| `terminal` | いいえ | 真偽値。省略時は偽。数値や文字列は拒否 |
| `required_tag` | いいえ | 文字列または `null`。前後の空白を除き、途中の空白を `_` にまとめる（配置物のタグと同じ規則で、突き合わせられるようにする）。省略・`null`・空白だけは「タグなし」。文字列以外は拒否 |

## 読込結果

`events` の順序を保った一覧で、各要素は `id`・`label`・`terminal`・`required_tag`（タグなしは `null`）です。1件でも不正があれば、一部だけを返さず全体を拒否します。入力は書き換えません。

## 言語非依存のテストケース

[events_cases.json](events_cases.json) の27ケース（受理7、拒否20）を、Pythonは `tests/test_portable_event_contract.py`、Godotは同じファイルの `GodotEventContractTests`（`godot/tests/test_event_contract.gd`）で、実際の読込処理に通して検証します。

## Python版とGodot版の一致

共有ケース27件は、Python版とGodot版で同じ結果になります。以前は、文字列でない `id` / `label`（Pythonは文字列に変換して受理）と、`required_tag` の途中の空白（Pythonはそのまま保持）で結果が違いましたが、Godot版の規則に合わせてPython版を直しました。`required_tag` を配置物のタグと同じ規則にしたのは、整形しないと配置物のタグ（途中の空白を `_` にまとめる）と一致せず、起動時に「タグが配置にありません」となるためです。

残る差は数値の表記だけです。JSONの `schema_version` の `1.0` のような整数値の小数表記は、どちらも1として受理します（共有ケースには含めません）。
