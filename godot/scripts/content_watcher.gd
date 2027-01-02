extends RefCounted
## 起動中の会話・キャラクター・配置ファイルの変化を約1秒ごとに確かめ、正しく読めた時だけ反映する。
## --watch-content を付けて起動した時だけ使う。乱数と評価ログには触れない。

const ContentLoader = preload("res://scripts/content_loader.gd")
const ConversationDeck = preload("res://scripts/conversation_deck.gd")
const ConversationController = preload("res://scripts/conversation_controller.gd")
const INTERVAL_MSEC := 1000
# {"責務": "画面に出す文を知らせる", "処理": "同じ回の成功と警告を1つの文につないで発行する", "引数": {"text": "表示する文"}, "戻り値": []}
signal announced(text: String)
var loader: ContentLoader
var catalog: Dictionary
var controller: ConversationController
var room_size: Vector2i
var apply_characters: Callable
var apply_placements: Callable
# ファイルごとの状態。raw は定義の相対パス、seen は最後に確かめた内容のSHA-256（読めない時は空文字）、
# reason は今の内容で最後に警告した理由、retry は画像が読めず再試行が要るか。
var files: Dictionary = {}
var pending_characters: Variant = null # 会話中に届いた、終了後に反映するキャラクター
var pending_placements: Variant = null # 会話中に届いた、終了後に反映する配置
var messages: Array[String] = [] # まだ表示していない文
var next_msec: int = 0


# {"責務": "監視する3ファイルと反映先を覚える",
#  "処理": "起動時に読んだ内容のハッシュを基準にし、会話の終了と会話デッキの差し替えを受け取る",
#  "引数": {"content_loader": "起動時に使ったローダー", "data": "load_project の結果", "target": "会話コントローラー", "characters_applier": "キャラクターを反映する関数", "placements_applier": "配置を反映する関数"}, "戻り値": []}
func _init(content_loader: ContentLoader, data: Dictionary, target: ConversationController, characters_applier: Callable, placements_applier: Callable) -> void:
	loader = content_loader
	catalog = data.events
	controller = target
	room_size = Vector2i(data.room.size.width, data.room.size.height)
	apply_characters = characters_applier
	apply_placements = placements_applier
	for key in ["characters", "placements", "conversations"]:
		files[key] = {"raw": data[key + "_path"], "seen": data[key + "_sha256"], "reason": "", "retry": false}
	controller.deck_replaced.connect(report_deck)
	controller.became_idle.connect(apply_pending)
	controller.idle_settled.connect(publish)


# {"責務": "約1秒に1回だけ変化を確かめる",
#  "処理": "実時間で間隔を空けて poll を呼ぶ",
#  "引数": [], "戻り値": ["この回の警告。なければ空文字"]}
func step() -> String:
	var now := Time.get_ticks_msec()
	if now < next_msec:
		return ""
	next_msec = now + INTERVAL_MSEC
	return poll()


# {"責務": "3ファイルのうち変わったものを読み直す",
#  "処理": "キャラクターと配置を先に反映（会話中は保留）してから会話デッキを差し替え、件数が新しいタグで数えられるようにする。最後にこの回の文をまとめて表示する",
#  "引数": [], "戻り値": ["この回の警告をつないだ文。なければ空文字"]}
func poll() -> String:
	var warnings: Array[String] = []
	collect(warnings, poll_characters())
	collect(warnings, poll_placements())
	if controller.phase == "idle":
		apply_pending()
	collect(warnings, poll_conversations())
	messages.append_array(warnings)
	publish()
	return "。".join(warnings)


# {"責務": "空でない警告を集める", "処理": "空文字は捨てる", "引数": {"warnings": "集め先", "warning": "警告"}, "戻り値": []}
func collect(warnings: Array[String], warning: String) -> void:
	if not warning.is_empty():
		warnings.append(warning)


# {"責務": "ファイルが変わったか、画像の再試行が要る時だけ中身を読む",
#  "処理": "1回読んだ内容でハッシュと解析を行い、ファイルはすぐ閉じる。内容が変わったら前の警告理由を忘れる",
#  "引数": {"key": "ファイルの種類"}, "戻り値": ["読み直し不要ならnull。読めない時は空の辞書、読めた時は text を持つ辞書"]}
func read_changed(key: String) -> Variant:
	var state: Dictionary = files[key]
	loader.error = ""
	var path := loader.path_for(state.raw)
	var file: FileAccess = null if path.is_empty() else FileAccess.open(path, FileAccess.READ)
	var text := "" if file == null else file.get_as_text()
	var current := "" if file == null else text.sha256_text()
	if file != null:
		file.close() # すぐ閉じる。開いたままだと Windows でエディターの置き換え保存が失敗する
	if current == state.seen and not state.retry:
		return null
	if current != state.seen:
		state.reason = ""
	state.seen = current
	state.retry = false
	loader.error = ""
	return {} if file == null else {"text": text}


# {"責務": "読んだ内容をJSONとして解析する",
#  "処理": "object が必要な時は形も確かめる",
#  "引数": {"source": "read_changed の結果", "key": "ファイルの種類", "object": "JSON object に限るか"}, "戻り値": ["data か、理由の reason を持つ辞書"]}
func parse_source(source: Dictionary, key: String, object: bool) -> Dictionary:
	if source.is_empty():
		return {"reason": "ファイルを読めません"}
	var parser := JSON.new()
	if parser.parse(source.text) != OK:
		return {"reason": "JSONが壊れています"}
	if object and not parser.data is Dictionary:
		return {"reason": "Invalid JSON object: " + str(files[key].raw)}
	return {"data": parser.data}


# {"責務": "キャラクター定義が変わっていれば読み直して保留する",
#  "処理": "起動時と同じ検査と画像読込を通す。画像が読めなければ次の間隔で再試行する",
#  "引数": [], "戻り値": ["警告。なければ空文字"]}
func poll_characters() -> String:
	var source: Variant = read_changed("characters")
	if source == null:
		return ""
	var parsed := parse_source(source, "characters", true)
	if parsed.has("reason"):
		return warn("characters", parsed.reason)
	var items := loader.load_characters(parsed.data, room_size)
	if not loader.error.is_empty():
		files.characters.retry = loader.image_error
		return warn("characters", loader.error)
	pending_characters = items
	return ""


# {"責務": "配置が変わっていれば読み直して保留する",
#  "処理": "起動時と同じ検査と画像読込を通す。画像が読めなければ次の間隔で再試行する",
#  "引数": [], "戻り値": ["警告。なければ空文字"]}
func poll_placements() -> String:
	var source: Variant = read_changed("placements")
	if source == null:
		return ""
	var parsed := parse_source(source, "placements", true)
	if parsed.has("reason"):
		return warn("placements", parsed.reason)
	var items := loader.load_placements(parsed.data.get("objects"), float(room_size.x), float(room_size.y))
	if not loader.error.is_empty():
		files.placements.retry = loader.image_error
		return warn("placements", loader.error)
	pending_placements = items
	return ""


# {"責務": "会話ファイルが変わっていれば読み直す",
#  "処理": "起動時と同じ正規化をしてコントローラーへ渡す。会話中の保留はコントローラーが行う",
#  "引数": [], "戻り値": ["警告。なければ空文字"]}
func poll_conversations() -> String:
	var source: Variant = read_changed("conversations")
	if source == null:
		return ""
	var parsed := parse_source(source, "conversations", false)
	if parsed.has("reason"):
		return warn("conversations", parsed.reason)
	var deck := ConversationDeck.parse(parsed.data, catalog)
	if not deck.error.is_empty():
		return warn("conversations", deck.error)
	controller.replace_deck(deck.cards)
	return ""


# {"責務": "保留した配置とキャラクターを反映する",
#  "処理": "会話・イベント中でない時に呼ばれる。反映したら成功の文を足し、端末にも出す",
#  "引数": [], "戻り値": []}
func apply_pending() -> void:
	if pending_placements != null:
		var items: Array = pending_placements
		pending_placements = null
		apply_placements.call(items)
		print("PLACEMENTS_RELOADED count=", items.size())
		messages.append("配置を読み込み直しました（%d個）" % items.size())
	if pending_characters != null:
		var items: Array = pending_characters
		pending_characters = null
		apply_characters.call(items)
		print("CHARACTERS_RELOADED count=", items.size())
		messages.append("キャラクター設定を読み込み直しました")


# {"責務": "会話デッキの差し替えを知らせる文を足す",
#  "処理": "実行できる会話の件数を添える。端末にも件数を出す",
#  "引数": {"count": "実行できる会話の件数"}, "戻り値": []}
func report_deck(count: int) -> void:
	print("CONVERSATION_RELOADED runnable=", count)
	messages.append("会話を読み込み直しました（%d件）" % count)


# {"責務": "たまった文を1つにつないで表示へ渡す",
#  "処理": "文がなければ何もしない。渡したら空にする",
#  "引数": [], "戻り値": []}
func publish() -> void:
	if messages.is_empty():
		return
	var text := "。".join(messages)
	messages.clear()
	announced.emit(text)


# {"責務": "読み直せなかった理由を記録する",
#  "処理": "同じ内容で同じ理由なら何も出さない。そうでなければ push_warning に出し、画面用の文を返す",
#  "引数": {"key": "ファイルの種類", "reason": "理由"}, "戻り値": ["画面に出す文。繰り返しなら空文字"]}
func warn(key: String, reason: String) -> String:
	var state: Dictionary = files[key]
	if state.reason == reason:
		return ""
	state.reason = reason
	var names: Array = {"characters": ["キャラクター設定", "設定"], "placements": ["配置", "配置"], "conversations": ["会話", "会話"]}[key]
	push_warning("%sを読み直せません: %s (%s)" % [names[0], reason, str(state.raw)])
	return "%sを読み直せません（%s）。今の%sのまま続けます" % [names[0], reason, names[1]]
