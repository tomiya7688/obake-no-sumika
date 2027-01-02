extends RefCounted
## Pair choreography and shared say/move/take/put sequencing; no rendering.

const ScriptedEvents = preload("res://scripts/scripted_events.gd")
const ObjectModel = preload("res://scripts/object_model.gd")
const EventCatalog = preload("res://scripts/event_catalog.gd")
# {"責務": "会話の後に2匹を停止させておく秒数を定める", "処理": "cancel() が各ゴーストの action_timer に渡し、通常の自由行動へ戻るまでの停止時間にする", "値": "2.0秒", "補足": "判断の記録 docs/decisions/0003-conversation-afterglow.md。afterglow の1.2秒は変えない"}
const AFTERGLOW_STOP_SECONDS: float = 2.0
# {"責務": "会話デッキを差し替えたことを知らせる", "処理": "差し替えを適用した直後に発行する", "引数": {"count": "実行できる会話の件数"}, "戻り値": []}
signal deck_replaced(count: int)
# {"責務": "会話が終わって手が空いたことを知らせる", "処理": "cancel() で状態を戻した直後、保留中の会話デッキを適用する前に発行する", "引数": {}, "戻り値": []}
signal became_idle
# {"責務": "会話終了時の差し替えがすべて済んだことを知らせる", "処理": "cancel() の最後に発行する", "引数": {}, "戻り値": []}
signal idle_settled
var ghosts: Array
var deck: Array
var all_cards: Array = [] # 絞り込む前の会話カード。配置が変わったらここから選び直す
var pending_cards: Variant = null # 会話中に届いた、終了後に差し替える会話カード
var pending_catalog: Variant = null # pending_cards と組で保留するイベント目録
var distance: float
var phase: String = "idle"
var seeker: Variant = null
var receiver: Variant = null
var steps: Array = []
var step_index: int = 0
var timer: float = 0.0
var deadline: float = 0.0
var completed_count: int = 0
var objects: Dictionary = {}
var unavailable_count: int = 0
var movers: Array = []
var needs_alignment: bool = false
var eating: Variant = null
var meeting_point := Vector2.ZERO
var catalog: Dictionary
var events: RefCounted
var last_event: String = ""


# {"責務": "2匹・配置物・会話デッキを結び付けて初期化する",
#  "処理": "タグで配置物を引けるようにし、実行できる会話だけをデッキに入れる。相手を設定し、水浴びの行き先を渡す",
#  "引数": {"models": "おばけの配列", "cards": "会話カード", "conversation_distance": "会話距離", "placements": "配置物の配列", "event_catalog": "イベントカタログ"}, "戻り値": []}
func _init(models: Array, cards: Array, conversation_distance: float, placements: Array = [], event_catalog: Dictionary = {}) -> void:
	ghosts = models
	catalog = event_catalog
	for item in placements:
		if not item.tag.is_empty():
			objects[item.tag] = item
	_load_cards(cards)
	distance = conversation_distance
	events = ScriptedEvents.new(ghosts, objects, distance)
	for ghost in ghosts:
		ghost.conversation_available = not deck.is_empty()
		ghost.partner = weakref(ghosts[1] if ghost == ghosts[0] else ghosts[0])
	update_bath_points()


# {"責務": "2匹の水浴びの行き先を今の水場に合わせる",
#  "処理": "表示中の water 置物があればその上の位置を、なければ null を渡す。乱数は使わない",
#  "引数": {}, "戻り値": []}
func update_bath_points() -> void:
	var water: Variant = objects.get("water")
	for ghost in ghosts:
		ghost.set_bath_point(water.position + Vector2(0, -12) if water != null and water.visible else null)


# {"責務": "配置が変わった時に、会話が指す物と使えるカードを入れ直す",
#  "処理": "ScriptedEvents と共有する objects は参照を保って中身を入れ替え、全カードから選び直して会話の可否と水浴びの行き先を更新する。会話の読み直しではないので deck_replaced は出さない。会話中でない時だけ呼ぶ",
#  "引数": {"placements": "配置物の配列"}, "戻り値": []}
func update_placements(placements: Array) -> void:
	objects.clear()
	for item in placements:
		if not item.tag.is_empty():
			objects[item.tag] = item
	_load_cards(all_cards)
	_update_availability()
	update_bath_points()


# {"責務": "会話デッキの有無を2匹へ反映する",
#  "処理": "conversation_available を更新し、会話が0件なら talk_request も下ろす",
#  "引数": {}, "戻り値": []}
func _update_availability() -> void:
	for ghost in ghosts:
		ghost.conversation_available = not deck.is_empty()
		if deck.is_empty():
			ghost.talk_request = false


# {"責務": "実行できる会話だけをデッキに入れ直す",
#  "処理": "配置物やイベントが足りないカードを除き、除いた数を unavailable_count に数える。乱数は使わない",
#  "引数": {"cards": "会話カード"}, "戻り値": []}
func _load_cards(cards: Array) -> void:
	all_cards = cards
	deck = []
	unavailable_count = 0
	for card in cards:
		var available := true
		for instruction in card.steps:
			if instruction.type in ["move", "take", "put", "eat"] and not objects.has(instruction.tag):
				available = false
			if instruction.type == "event":
				if not catalog.has(instruction.event) or instruction.event not in EventCatalog.IMPLEMENTED:
					available = false
				else:
					var tag: String = catalog[instruction.event].required_tag
					if not tag.is_empty() and not objects.has(tag):
						available = false
					if instruction.event == "game_device" and not objects.has(tag if not tag.is_empty() else "game_device"):
						available = false
		if available:
			deck.append(card)
		else:
			unavailable_count += 1


# {"責務": "会話デッキの差し替えを受け付ける",
#  "処理": "会話中でなければすぐ差し替える。会話中は保持し、その会話が終わった時に差し替える（後から届いた分で上書きする）",
#  "引数": {"cards": "新しい会話カード", "event_catalog": "cards を作った時のイベント目録。省くと今の目録のまま"}, "戻り値": []}
func replace_deck(cards: Array, event_catalog: Variant = null) -> void:
	pending_cards = cards
	if event_catalog != null:
		pending_catalog = event_catalog
	if phase == "idle":
		_apply_pending_deck()


# {"責務": "保持した会話カードへ差し替える",
#  "処理": "目録を先に入れ替えてから、デッキと conversation_available を更新する。会話が0件なら talk_request も下ろす。位置・行動・完了数などの状態は変えない",
#  "引数": [], "戻り値": []}
func _apply_pending_deck() -> void:
	if pending_cards == null:
		return
	if pending_catalog != null:
		catalog = pending_catalog
		pending_catalog = null
	_load_cards(pending_cards)
	pending_cards = null
	_update_availability()
	deck_replaced.emit(deck.size())


func choose_card(random: RandomNumberGenerator) -> Dictionary:
	var total := 0.0
	for card in deck:
		total += float(card.weight)
	var roll := random.randf() * total
	for card in deck:
		roll -= float(card.weight)
		if roll <= 0:
			return card
	return deck.back() if not deck.is_empty() else {}


func start(initiator: Variant) -> bool:
	if phase != "idle" or deck.is_empty() or initiator not in ghosts:
		return false
	seeker = initiator
	receiver = ghosts[1] if seeker == ghosts[0] else ghosts[0]
	steps = choose_card(seeker.rng).steps.duplicate(true)
	step_index = 0
	needs_alignment = false
	movers = []
	deadline = 25.0
	phase = "seek"
	for ghost in ghosts:
		ghost.talk_request = false
		ghost.conversation_available = false
	seeker.conversation_controlled = true
	# Do not modify the receiver's action, movement, target, turn or loop yet.
	seeker.go_to(receiver.position, "seek_talk", 90)
	return true


func lock(ghost: Variant) -> void:
	ghost.conversation_controlled = true
	ghost.target = null
	ghost.talk_text = ""
	if ghost.action != "loop":
		ghost.velocity = Vector2.ZERO
		ghost.pending_velocity = Vector2.ZERO
		ghost.action = "talk_wait"


func motion_finished() -> bool:
	for ghost in ghosts:
		if ghost.action == "loop" or ghost.turning:
			return false
	return true


func align_pair(center: Variant = null) -> void:
	var left = ghosts[0] if ghosts[0].position.x <= ghosts[1].position.x else ghosts[1]
	var right = ghosts[1] if left == ghosts[0] else ghosts[0]
	var gap := maxf(distance, left.half_size.x + right.half_size.x + 36)
	var x: float = receiver.position.x + (gap * 0.5 if receiver == left else -gap * 0.5)
	if center != null:
		x = center.x
	x = clampf(x, left.bounds.position.x + gap * 0.5, right.bounds.end.x - gap * 0.5)
	var y := clampf(receiver.position.y, maxf(left.bounds.position.y, right.bounds.position.y), minf(left.bounds.end.y, right.bounds.end.y))
	if center != null:
		y = clampf(center.y, maxf(left.bounds.position.y, right.bounds.position.y), minf(left.bounds.end.y, right.bounds.end.y))
	left.go_to(Vector2(x - gap * 0.5, y), "talk_align", 60)
	right.go_to(Vector2(x + gap * 0.5, y), "talk_align", 60)
	phase = "align"


# {"責務": "会話カードの次の手順を実行する",
#  "処理": "必要なら再整列し、台詞・移動・取り出し・収納・食事・イベントのいずれかを始める",
#  "引数": [], "戻り値": []}
func advance_sequence() -> void:
	for ghost in ghosts:
		ghost.talk_text = ""
		ghost.action = "talk"
	# A move is allowed to involve only one actor. Rejoin only before speaking.
	if needs_alignment and (step_index >= steps.size() or steps[step_index].type in ["say", "event"]):
		needs_alignment = false
		deadline = 25.0
		align_pair(meeting_point)
		return
	if step_index >= steps.size():
		phase = "afterglow"
		timer = 1.2
		return
	var instruction: Dictionary = steps[step_index]
	step_index += 1
	if instruction.type == "event":
		if events.start(instruction.event, catalog[instruction.event]):
			phase = "event"
		else:
			cancel()
		return
	if instruction.type in ["move", "take", "put", "eat"]:
		var item = objects[instruction.tag]
		var actors: Array = [seeker, receiver] if instruction.actor == "both" else []
		if actors.is_empty():
			for ghost in ghosts:
				if ghost.id == instruction.actor:
					actors.append(ghost)
		for ghost in ghosts:
			lock(ghost)
			ghost.action = "sequence_wait"
		if instruction.type == "move":
			movers = actors
			var destination: Vector2 = item.move_destination()
			for index in actors.size():
				var offset := (index * 2 - (actors.size() - 1)) * 54
				actors[index].go_to(destination + Vector2(offset, -38), "sequence_move", 75)
			needs_alignment = true
			deadline = 25.0
			phase = "object_move"
		elif instruction.type == "eat":
			# takeと同じくbothは開始側が食べる。持っていなければ持ってから食べる。
			ObjectModel.release_others(objects.values(), actors[0], item)
			item.start_eating(actors[0])
			eating = item
			phase = "eating"
		else:
			if instruction.type == "take":
				# 手も口も1個まで。別の物を持っていれば先に置く。
				ObjectModel.release_others(objects.values(), actors[0], item)
				# As in Python, `both` takes out once, by the initiator.
				item.hold(actors[0])
			else:
				item.put_away()
			phase = "object_pause"
			timer = 0.8
		return
	for ghost in ghosts:
		if ghost.id == instruction.speaker:
			ghost.talk_text = instruction.text
	timer = clampf(1.3 + instruction.text.length() * 0.055, 1.5, 4.0)
	phase = "talk"


# {"責務": "持たれている物を追従させてから会話の進行を1回分進める",
#  "処理": "追従、待機中の会話開始、イベント、移動期限、各段階の遷移",
#  "引数": ["経過秒"], "戻り値": []}
func step(delta: float) -> void:
	for item in objects.values():
		item.follow()
	if phase == "idle":
		for ghost in ghosts:
			if ghost.talk_request:
				start(ghost)
				break
		return
	if phase == "event":
		var status: String = events.step(delta)
		if status == "complete":
			last_event = events.id
			var terminal: bool = catalog[events.id].terminal
			events.cancel()
			if terminal:
				completed_count += 1
				cancel()
			else:
				needs_alignment = true
				meeting_point = (ghosts[0].position + ghosts[1].position) * 0.5
				advance_sequence()
		elif status == "failed":
			cancel()
		return
	if phase in ["seek", "wait_motion", "align", "face", "object_move"]:
		deadline -= delta
		if deadline <= 0:
			cancel()
			return
	match phase:
		"seek":
			if seeker.position.distance_to(receiver.position) <= distance:
				lock(seeker)
				lock(receiver)
				phase = "wait_motion"
			else:
				seeker.go_to(receiver.position, "seek_talk", 90)
		"wait_motion":
			if motion_finished():
				align_pair()
		"align":
			if ghosts[0].target == null and ghosts[1].target == null and motion_finished():
				for ghost in ghosts:
					var other = ghosts[1] if ghost == ghosts[0] else ghosts[0]
					ghost.face_toward(1 if ghost.position.x < other.position.x else -1)
					ghost.action = "talk_turn"
				phase = "face"
		"face":
			if motion_finished():
				phase = "settle"
				timer = 0.25
		"object_move":
			var arrived := motion_finished()
			for ghost in movers:
				arrived = arrived and ghost.target == null
			if arrived:
				meeting_point = Vector2.ZERO
				for ghost in movers:
					meeting_point += ghost.position
				meeting_point /= movers.size()
				movers = []
				advance_sequence()
		"eating":
			# 乱数は使わず経過時間だけで進める。
			if eating.advance_eating(delta):
				eating.put_away()
				eating = null
				phase = "object_pause"
				timer = 0.6
		"settle", "talk", "object_pause", "afterglow":
			timer -= delta
			if timer <= 0:
				if phase == "afterglow":
					completed_count += 1
					cancel()
				else:
					advance_sequence()


# {"責務": "会話を終了・中断して2匹を通常行動へ戻す",
#  "処理": "イベント片付け、かじった食べ物の収納、持っている物を置く、拘束と進行状態の解除。会話の後の停止の間は驚かしを始めさせない。最後に、手が空いたことを知らせ、会話中に届いた会話デッキがあれば差し替える", "引数": {}, "戻り値": []}
func cancel() -> void:
	events.cancel()
	# かじった後の食べ物は床へ置かずに片付ける。まだ口を付けていなければ普通に置く。
	if eating != null and eating.food_left() < 1.0:
		eating.put_away()
	eating = null
	for item in objects.values():
		item.release()
	for ghost in ghosts:
		ghost.conversation_controlled = false
		ghost.conversation_available = not deck.is_empty()
		ghost.talk_request = false
		ghost.talk_text = ""
		ghost.talk_cooldown = ghost.rng.randf_range(12, 24)
		ghost.target = null
		ghost.startle_cooldown = maxf(ghost.startle_cooldown, AFTERGLOW_STOP_SECONDS)
		if ghost.action != "loop":
			ghost.action = "stop"
			ghost.velocity = Vector2.ZERO
			ghost.pending_velocity = Vector2.ZERO
			ghost.action_timer = AFTERGLOW_STOP_SECONDS
	phase = "idle"
	steps = []
	movers = []
	needs_alignment = false
	seeker = null
	receiver = null
	became_idle.emit()
	_apply_pending_deck()
	idle_settled.emit()


func snapshot() -> Dictionary:
	var actor_ids: Array = []
	for ghost in movers:
		actor_ids.append(ghost.id)
	return {"phase": phase, "initiator": seeker.id if seeker != null else null, "step": step_index, "completed": completed_count, "movers": actor_ids, "event": events.snapshot(), "last_event": last_event}
