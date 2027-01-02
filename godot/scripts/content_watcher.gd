extends RefCounted
## 起動中の部屋・イベント定義・会話・キャラクター・配置ファイル（と画像の中身）の変化を約1秒ごとに確かめ、正しく読めた時だけ反映する。
## --watch-content を付けて起動した時だけ使う。乱数と評価ログには触れない。

const ContentLoader = preload("res://scripts/content_loader.gd")
const ConversationDeck = preload("res://scripts/conversation_deck.gd")
const ConversationController = preload("res://scripts/conversation_controller.gd")
const EventCatalog = preload("res://scripts/event_catalog.gd")
const INTERVAL_MSEC := 1000
# ファイルの種類ごとの、警告で使う [対象の名前, 続ける時の呼び方]
const NAMES := {"room": ["部屋", "部屋"], "events": ["イベント定義", "イベント定義"], "characters": ["キャラクター設定", "設定"], "placements": ["配置", "配置"], "conversations": ["会話", "会話"]}
# {"責務": "画面に出す文を知らせる", "処理": "同じ回の成功と警告を1つの文につないで発行する", "引数": {"text": "表示する文"}, "戻り値": []}
signal announced(text: String)
var loader: ContentLoader
var catalog: Dictionary # 最後に読めたイベント目録。コントローラーの目録は会話中は古いままのことがある
var conversation_source: Variant # 最後に読めた会話JSON（解析済み）
var controller: ConversationController
var room_size: Vector2i
var apply_characters: Callable
var apply_placements: Callable
var apply_room: Callable
# ファイルごとの状態。raw は定義の相対パス、seen は最後に確かめた内容のSHA-256（読めない時は空文字）、
# reason は最後に警告した理由。characters と placements は、最後に試みた時の画像のハッシュ images と、
# まだ反映に成功していないJSONの変更があるか json_changed も持つ。
var files: Dictionary = {}
var pending_room: Variant = null # 会話中に届いた、終了後に反映する部屋
var pending_characters: Variant = null # 会話中に届いた、終了後に反映するキャラクター
var pending_placements: Variant = null # 会話中に届いた、終了後に反映する配置
var pending_characters_json: bool = false # 保留中のキャラクターにJSONの変更が含まれるか
var pending_placements_json: bool = false # 保留中の配置にJSONの変更が含まれるか
var deck_events_changed: bool = false # 次のデッキ差し替えにイベント定義の変更が含まれるか
var deck_conversations_changed: bool = false # 次のデッキ差し替えに会話の変更が含まれるか
var messages: Array[String] = [] # まだ表示していない文
var next_msec: int = 0


# {"責務": "監視するファイルと反映先を覚える",
#  "処理": "起動時に読んだ内容と画像のハッシュを基準にし、会話の終了と会話デッキの差し替えを受け取る",
#  "引数": {"content_loader": "起動時に使ったローダー", "data": "load_project の結果", "target": "会話コントローラー", "characters_applier": "キャラクターを反映する関数", "placements_applier": "配置を反映する関数", "room_applier": "部屋を反映する関数"}, "戻り値": []}
func _init(content_loader: ContentLoader, data: Dictionary, target: ConversationController, characters_applier: Callable, placements_applier: Callable, room_applier: Callable) -> void:
	loader = content_loader
	catalog = data.events
	conversation_source = data.conversations_source
	controller = target
	room_size = Vector2i(data.room.size.width, data.room.size.height)
	apply_characters = characters_applier
	apply_placements = placements_applier
	apply_room = room_applier
	for key in NAMES:
		files[key] = {"raw": data[key + "_path"], "seen": data[key + "_sha256"], "reason": "", "images": data.get(key + "_images", {}), "json_changed": false}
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


# {"責務": "変わったファイルを読み直す",
#  "処理": "部屋・キャラクター・配置を先に反映（会話中は保留）してからイベント定義と会話のデッキを差し替え、件数が新しいタグで数えられるようにする。最後にこの回の文をまとめて表示する",
#  "引数": [], "戻り値": ["この回の警告をつないだ文。なければ空文字"]}
func poll() -> String:
	var warnings: Array[String] = []
	collect(warnings, poll_room())
	collect(warnings, poll_characters())
	collect(warnings, poll_placements())
	if controller.phase == "idle":
		apply_pending()
	poll_deck(warnings)
	messages.append_array(warnings)
	publish()
	return "。".join(warnings)


# {"責務": "空でない警告を集める", "処理": "空文字は捨てる", "引数": {"warnings": "集め先", "warning": "警告"}, "戻り値": []}
func collect(warnings: Array[String], warning: String) -> void:
	if not warning.is_empty():
		warnings.append(warning)


# {"責務": "ファイルか、その画像が変わった時だけ中身を読む",
#  "処理": "1回読んだ内容でハッシュと解析を行い、ファイルはすぐ閉じる。画像は最後に試みた時のハッシュと比べる。JSONが変わったら前の警告理由を忘れる",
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
	if current == state.seen and not images_changed(state):
		return null
	if current != state.seen:
		state.reason = ""
		state.json_changed = true
	state.seen = current
	loader.error = ""
	return {} if file == null else {"text": text}


# {"責務": "最後に試みた時から画像の中身が変わったかを返す",
#  "処理": "記録した画像ごとにディスク上のハッシュと比べる。復号はしない",
#  "引数": {"state": "ファイルの状態"}, "戻り値": ["1つでも違えば真"]}
func images_changed(state: Dictionary) -> bool:
	for raw in state.images:
		if loader.image_sha256(raw) != state.images[raw]:
			return true
	return false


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


# {"責務": "部屋の定義が変わっていれば読み直して保留する",
#  "処理": "起動時と同じ検査を通す",
#  "引数": [], "戻り値": ["警告。なければ空文字"]}
func poll_room() -> String:
	var source: Variant = read_changed("room")
	if source == null:
		return ""
	var parsed := parse_source(source, "room", true)
	if parsed.has("reason"):
		return warn("room", parsed.reason)
	var next := loader.load_room(parsed.data)
	if not loader.error.is_empty():
		return warn("room", loader.error)
	files.room.reason = ""
	pending_room = next
	return ""


# {"責務": "キャラクター定義か画像が変わっていれば読み直して保留する",
#  "処理": "起動時と同じ検査と画像読込を通し、読んだ画像のハッシュを覚える。JSONを解析できない時は画像を見ない",
#  "引数": [], "戻り値": ["警告。なければ空文字"]}
func poll_characters() -> String:
	var source: Variant = read_changed("characters")
	if source == null:
		return ""
	var state: Dictionary = files.characters
	var parsed := parse_source(source, "characters", true)
	if parsed.has("reason"):
		state.images = {}
		return warn("characters", parsed.reason)
	var items := loader.load_characters(parsed.data, room_size)
	state.images = loader.image_hashes.duplicate()
	if not loader.error.is_empty():
		return warn("characters", loader.error)
	state.reason = ""
	pending_characters = items
	pending_characters_json = pending_characters_json or state.json_changed
	state.json_changed = false
	return ""


# {"責務": "配置か画像が変わっていれば読み直して保留する",
#  "処理": "起動時と同じ検査と画像読込を通し、読んだ画像のハッシュを覚える。JSONを解析できない時は画像を見ない",
#  "引数": [], "戻り値": ["警告。なければ空文字"]}
func poll_placements() -> String:
	var source: Variant = read_changed("placements")
	if source == null:
		return ""
	var state: Dictionary = files.placements
	var parsed := parse_source(source, "placements", true)
	if parsed.has("reason"):
		state.images = {}
		return warn("placements", parsed.reason)
	var items := loader.load_placements(parsed.data.get("objects"), float(room_size.x), float(room_size.y))
	state.images = loader.image_hashes.duplicate()
	if not loader.error.is_empty():
		return warn("placements", loader.error)
	state.reason = ""
	pending_placements = items
	pending_placements_json = pending_placements_json or state.json_changed
	state.json_changed = false
	return ""


# {"責務": "イベント定義か会話が変わっていればデッキを作り直して渡す",
#  "処理": "両方を読んだ後、最後に読めた会話JSONを最新の目録で正規化し直し、目録と組で1回だけコントローラーへ渡す。会話中の保留はコントローラーが行う",
#  "引数": {"warnings": "警告の集め先"}, "戻り値": []}
func poll_deck(warnings: Array[String]) -> void:
	var events_changed := false
	var conversations_changed := false
	var source: Variant = read_changed("events")
	if source != null:
		var parsed := parse_source(source, "events", true)
		var result := {} if parsed.has("reason") else EventCatalog.parse(parsed.data)
		if parsed.has("reason"):
			collect(warnings, warn("events", parsed.reason))
		elif not result.error.is_empty():
			collect(warnings, warn("events", result.error))
		else:
			files.events.reason = ""
			catalog = result.events
			events_changed = true
	source = read_changed("conversations")
	if source != null:
		var parsed := parse_source(source, "conversations", false)
		if parsed.has("reason"):
			collect(warnings, warn("conversations", parsed.reason))
		else:
			files.conversations.reason = ""
			conversation_source = parsed.data
			conversations_changed = true
	if not events_changed and not conversations_changed:
		return
	var deck := ConversationDeck.parse(conversation_source, catalog)
	if not deck.error.is_empty():
		collect(warnings, warn("conversations", deck.error))
		return
	deck_events_changed = deck_events_changed or events_changed
	deck_conversations_changed = deck_conversations_changed or conversations_changed
	controller.replace_deck(deck.cards, catalog)


# {"責務": "保留した部屋・配置・キャラクターを反映する",
#  "処理": "会話・イベント中でない時に呼ばれる。部屋を先に反映する。反映したら成功の文を足し、端末にも出す。画像だけの変更は画像の文にする",
#  "引数": [], "戻り値": []}
func apply_pending() -> void:
	if pending_room != null:
		var next: Dictionary = pending_room
		pending_room = null
		apply_room.call(next)
		print("ROOM_RELOADED")
		messages.append("部屋を読み込み直しました")
	if pending_placements != null:
		var items: Array = pending_placements
		pending_placements = null
		apply_placements.call(items)
		print("PLACEMENTS_RELOADED count=", items.size())
		messages.append("配置を読み込み直しました（%d個）" % items.size() if pending_placements_json else "配置物の画像を読み込み直しました")
		pending_placements_json = false
	if pending_characters != null:
		var items: Array = pending_characters
		pending_characters = null
		apply_characters.call(items)
		print("CHARACTERS_RELOADED count=", items.size())
		messages.append("キャラクター設定を読み込み直しました" if pending_characters_json else "キャラクターの画像を読み込み直しました")
		pending_characters_json = false


# {"責務": "会話デッキの差し替えを知らせる文を足す",
#  "処理": "何が変わったか（会話・イベント定義・両方）に合わせ、実行できる会話の件数を添える。端末にも件数を出す",
#  "引数": {"count": "実行できる会話の件数"}, "戻り値": []}
func report_deck(count: int) -> void:
	if deck_events_changed:
		print("EVENTS_RELOADED runnable=", count)
	if deck_conversations_changed or not deck_events_changed:
		print("CONVERSATION_RELOADED runnable=", count)
	if not deck_events_changed:
		messages.append("会話を読み込み直しました（%d件）" % count)
	elif deck_conversations_changed:
		messages.append("イベント定義を読み込み直しました。会話を読み込み直しました（%d件）" % count)
	else:
		messages.append("イベント定義を読み込み直しました（会話%d件）" % count)
	deck_events_changed = false
	deck_conversations_changed = false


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
#  "処理": "前に出した理由と同じなら何も出さない。そうでなければ push_warning に出し、画面用の文を返す",
#  "引数": {"key": "ファイルの種類", "reason": "理由"}, "戻り値": ["画面に出す文。繰り返しなら空文字"]}
func warn(key: String, reason: String) -> String:
	var state: Dictionary = files[key]
	if state.reason == reason:
		return ""
	state.reason = reason
	var names: Array = NAMES[key]
	push_warning("%sを読み直せません: %s (%s)" % [names[0], reason, str(state.raw)])
	return "%sを読み直せません（%s）。今の%sのまま続けます" % [names[0], reason, names[1]]
