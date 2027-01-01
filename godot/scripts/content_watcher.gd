extends RefCounted
## 起動中の会話ファイルの変化を約1秒ごとに確かめ、正しく読めた時だけ会話デッキを差し替える。
## --watch-content を付けて起動した時だけ使う。乱数と評価ログには触れない。

const ContentLoader = preload("res://scripts/content_loader.gd")
const ConversationDeck = preload("res://scripts/conversation_deck.gd")
const ConversationController = preload("res://scripts/conversation_controller.gd")
const INTERVAL_MSEC := 1000
var loader: ContentLoader
var raw_path: Variant
var catalog: Dictionary
var controller: ConversationController
var seen: String # 最後に確かめた内容のSHA-256。読めない時は空文字
var next_msec: int = 0


# {"責務": "監視する会話ファイルと差し替え先を覚える",
#  "処理": "起動時に読んだ内容のハッシュを基準にする",
#  "引数": {"content_loader": "起動時に使ったローダー", "path": "定義にある会話の相対パス", "sha256": "起動時に読んだ内容のハッシュ", "events": "起動時のイベント目録", "target": "会話コントローラー"}, "戻り値": []}
func _init(content_loader: ContentLoader, path: Variant, sha256: String, events: Dictionary, target: ConversationController) -> void:
	loader = content_loader
	raw_path = path
	seen = sha256
	catalog = events
	controller = target


# {"責務": "約1秒に1回だけ変化を確かめる",
#  "処理": "実時間で間隔を空けて poll を呼ぶ",
#  "引数": [], "戻り値": ["画面に出す警告。なければ空文字"]}
func step() -> String:
	var now := Time.get_ticks_msec()
	if now < next_msec:
		return ""
	next_msec = now + INTERVAL_MSEC
	return poll()


# {"責務": "会話ファイルが変わっていれば読み直す",
#  "処理": "1回読んだ内容でハッシュと解析を行う。変化がなければ何もしないので、同じ壊れた内容では警告を繰り返さない。不在・壊れたJSONは今の会話のまま警告し、正しく読めたら起動時と同じ正規化をしてコントローラーへ渡す",
#  "引数": [], "戻り値": ["画面に出す警告。なければ空文字"]}
func poll() -> String:
	loader.error = ""
	var path := loader.path_for(raw_path)
	var file: FileAccess = null if path.is_empty() else FileAccess.open(path, FileAccess.READ)
	var text := "" if file == null else file.get_as_text()
	var current := "" if file == null else text.sha256_text()
	if file != null:
		file.close() # すぐ閉じる。開いたままだと Windows でエディターの置き換え保存が失敗する
	if current == seen:
		return ""
	seen = current
	if file == null:
		return warn("ファイルを読めません")
	var parser := JSON.new()
	if parser.parse(text) != OK:
		return warn("JSONが壊れています")
	var deck := ConversationDeck.parse(parser.data, catalog)
	if not deck.error.is_empty():
		return warn(deck.error)
	controller.replace_deck(deck.cards)
	return ""


# {"責務": "読み直せなかった理由を記録する",
#  "処理": "push_warning に出し、画面用の文を返す",
#  "引数": {"reason": "理由"}, "戻り値": ["画面に出す文"]}
func warn(reason: String) -> String:
	push_warning("会話を読み直せません: %s (%s)" % [reason, str(raw_path)])
	return "会話を読み直せません（%s）。今の会話のまま続けます" % reason
