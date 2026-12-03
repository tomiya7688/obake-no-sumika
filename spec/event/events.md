# イベント目録の読込契約

目的: 言語実装が `events.json`（会話から選ばれるイベントの目録）を同じ規則で読み込むための共通契約です。状態: Python版（`engine/event_repository.py`）が参照実装で、Godot版（`godot/scripts/event_catalog.gd`）とも共有ケースで照合し、全ケース一致しています。関連: [共通ケース](events_cases.json)、[移植・配布時の共有契約](../../docs/context/portability.md)。

## 入力

最上位は `schema_version`（数値の1）と `events`（空でない配列）を持つオブジェクトです。真偽値や文字列の `schema_version` は、1に見えても不正です。

各イベントはオブジェクトで、次の項目を持ちます。

| 項目 | 必須 | 規則 |
| --- | --- | --- |
| `id` | はい | 前後の空白を除いて空でない文字列。空白を除いた結果が同じものは重複として拒否 |
| `label` | はい | 前後の空白を除いて空でない文字列 |
| `terminal` | いいえ | 真偽値。省略時は偽。数値や文字列は拒否 |
| `required_tag` | いいえ | 前後の空白を除いた文字列。省略・`null`・空白だけは「タグなし」 |

## 読込結果

`events` の順序を保った一覧で、各要素は `id`・`label`・`terminal`・`required_tag`（タグなしは `null`）です。1件でも不正があれば、一部だけを返さず全体を拒否します。入力は書き換えません。

## 言語非依存のテストケース

[events_cases.json](events_cases.json) の23ケース（受理6、拒否17）を、Pythonは `tests/test_portable_event_contract.py`、Godotは同じファイルの `GodotEventContractTests`（`godot/tests/test_event_contract.gd`）で、実際の読込処理に通して検証します。

## 共有ケースの対象外（実装の差）

次は契約に含めず、実装によって結果が違います。

| 入力 | Python版 | Godot版 |
| --- | --- | --- |
| `id` / `label` が文字列でない（例: 数値の5） | 文字列に変換して受理（`"5"`） | 拒否 |
| `required_tag` の途中に空白（例: `"game  device"`） | そのまま保持 | 空白を `_` にまとめる（オブジェクトのタグの正規化と同じ） |

後者は、配置物のタグを突き合わせる時に効きます。タグを空白なしにしておけば差は出ません。
