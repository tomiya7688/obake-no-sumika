extends SceneTree

const GhostModel = preload("res://scripts/ghost_model.gd")
const ObjectModel = preload("res://scripts/object_model.gd")
const ConversationController = preload("res://scripts/conversation_controller.gd")
const FRAME := 1.0 / 60.0
const MOVEMENT := Rect2(0, 0, 960, 540)
const WATER := Rect2(0, 0, 0, 0)
const POINT := Vector2(500, 400)
var failures: Array[String] = []
var checks: int = 0


func _initialize() -> void:
	call_deferred("run_tests")


# {"責務": "条件を数え、失敗を記録する", "処理": "条件が偽なら失敗一覧へ追加してエラーを出す",
#  "引数": ["条件", "失敗時のメッセージ"], "戻り値": []}
func check(condition: bool, message: String) -> void:
	checks += 1
	if not condition:
		failures.append(message)
		push_error(message)


# {"責務": "水浴びだけを選ぶテスト用のおばけを作る", "処理": "bath 以外の重みを0にし、固定シードで指定の位置に置く",
#  "引数": ["個性の値", "開始位置"], "戻り値": ["おばけのモデル"]}
func make_ghost(personality: float, start: Vector2) -> GhostModel:
	var weights := {"stop": 1, "forward": 0, "turn": 0, "loop": 0, "dash": 0, "water_stop": 0, "seek_talk": 0, "bath": 100}
	var ghost := GhostModel.new({"id": "test", "display_name": "test", "native_facing": 1, "personality": personality, "start_position": [start.x, start.y], "behavior_weights": weights}, Vector2(64, 64), MOVEMENT, WATER, 4242)
	ghost.position = start
	return ghost


# {"責務": "相手同士にした2匹を作る", "処理": "互いを partner に設定し、浴びる側にだけ水場を渡す",
#  "引数": ["浴びる側の個性", "眺める側の個性"], "戻り値": ["浴びる側と眺める側の配列"]}
func make_pair(bather_personality: float, watcher_personality: float) -> Array:
	var bather := make_ghost(bather_personality, Vector2(300, 400))
	var watcher := make_ghost(watcher_personality, Vector2(700, 300))
	bather.partner = weakref(watcher)
	watcher.partner = weakref(bather)
	bather.bath_point = POINT
	return [bather, watcher]


# {"責務": "浴び始めるまで進める", "処理": "待ち時間を0にして、浴び中になるまで最大30秒 step する",
#  "引数": ["浴びる側", "眺める側"], "戻り値": ["浴び始めたら真"]}
func run_until_bath(bather: GhostModel, watcher: GhostModel) -> bool:
	bather.bath_cooldown = 0.0
	bather.action_timer = 0.0
	for frame in 30 * 60:
		bather.step(FRAME)
		watcher.step(FRAME)
		if bather.bathing:
			return true
	return false


# {"責務": "水場が無い時と待ち時間中は浴びないことを確かめる",
#  "処理": "水場なしで120秒進めた場合と、起動直後の待ち時間内の場合を調べる",
#  "引数": [], "戻り値": []}
func test_conditions() -> void:
	var dry := make_ghost(1.0, Vector2(300, 400))
	var picked := false
	for frame in 120 * 60:
		dry.step(FRAME)
		picked = picked or dry.is_bathing() or dry.watching
	check(not picked, "No bath without a water object")
	var early := make_ghost(1.0, Vector2(300, 400))
	early.bath_point = POINT
	for frame in 50 * 60:
		early.step(FRAME)
		picked = picked or early.is_bathing()
	check(not picked, "No bath before the first cooldown ends")


# {"責務": "水場へ向かって浴び、相手が眺め、終われば通常に戻ることを確かめる",
#  "処理": "浴び始めの位置と、相手の停止と向き、終了後の状態と待ち時間を調べる",
#  "引数": [], "戻り値": []}
func test_bath_and_watch() -> void:
	var pair := make_pair(0.92, 1.08)
	var bather: GhostModel = pair[0]
	var watcher: GhostModel = pair[1]
	check(run_until_bath(bather, watcher), "Ghost reaches the water and bathes")
	check(bather.position.distance_to(POINT) < 0.01 and bather.action == "bath", "Bathes at the water object")
	watcher.step(FRAME)
	check(watcher.watching and watcher.action == "watch_bath", "Partner watches the bath")
	var stayed: Vector2 = watcher.position
	var swayed := false
	var watch_frames := 0
	for frame in 10 * 60:
		bather.step(FRAME)
		watcher.step(FRAME)
		if not watcher.watching:
			break
		watch_frames += 1
		swayed = swayed or absf(bather.angle) > 0.02
	check(watch_frames > 60 and watcher.position == stayed, "Watcher stays still for a while")
	check(watcher.facing == -1, "Watcher faces the bather")
	check(swayed, "Bather sways in the water")
	for frame in 10 * 60:
		bather.step(FRAME)
		watcher.step(FRAME)
		check_once_watched(watcher, bather)
	check(not bather.bathing and bather.bath_cooldown > 200, "Bath ends and starts a long cooldown")


# {"責務": "浴び終わった水浴びを眺め直さないことを確かめる", "処理": "浴びが終わった後に眺めていれば失敗にする",
#  "引数": ["眺める側", "浴びる側"], "戻り値": []}
func check_once_watched(watcher: GhostModel, bather: GhostModel) -> void:
	if watcher.watching and not bather.bathing:
		failures.append("Watcher keeps watching after the bath")


# {"責務": "会話・クリック・光で水浴びと眺めが中断することを確かめる",
#  "処理": "浴び中にそれぞれの割り込みを入れ、1フレーム後の状態を調べる",
#  "引数": [], "戻り値": []}
func test_interrupts() -> void:
	for kind in ["conversation", "click", "light"]:
		var pair := make_pair(1.0, 1.0)
		var bather: GhostModel = pair[0]
		var watcher: GhostModel = pair[1]
		check(run_until_bath(bather, watcher), "Bath starts before " + kind)
		watcher.step(FRAME)
		for ghost in pair:
			if kind == "conversation":
				ghost.conversation_controlled = true
			elif kind == "click":
				ghost.go_to(Vector2(100, 100))
			else:
				ghost.set_light(true, ghost.position + Vector2(10, 0))
		bather.step(FRAME)
		watcher.step(FRAME)
		check(not bather.bathing and not watcher.watching, "Bath and watching stop on " + kind)


# {"責務": "会話中の相手は眺めないことを確かめる", "処理": "相手を会話拘束にしてから浴び始め、眺めないことを調べる",
#  "引数": [], "戻り値": []}
func test_busy_partner_does_not_watch() -> void:
	var pair := make_pair(1.0, 1.0)
	var bather: GhostModel = pair[0]
	var watcher: GhostModel = pair[1]
	bather.start_bath()
	watcher.conversation_controlled = true
	watcher.step(FRAME)
	check(not watcher.watching, "A partner in a conversation does not watch")


# {"責務": "2匹の性格差を確かめる", "処理": "個性0.92と1.08で浴びる秒数と眺める側の揺れを比べる",
#  "引数": [], "戻り値": []}
func test_personality_difference() -> void:
	var calm := make_ghost(0.92, Vector2(300, 400))
	var lively := make_ghost(1.08, Vector2(300, 400))
	check(calm.bath_seconds() > lively.bath_seconds() + 1.0, "The calm ghost bathes longer")
	for pair in [make_pair(1.0, 0.92), make_pair(1.0, 1.08)]:
		var watcher: GhostModel = pair[1]
		pair[0].start_bath()
		var swing := 0.0
		for frame in 60:
			watcher.step(FRAME)
			swing = maxf(swing, absf(watcher.angle))
		check((swing > 0.02) == (watcher.personality > 1.0), "Only the lively watcher fidgets (%.3f)" % swing)


# {"責務": "水場の置物がある時だけ行き先が渡ることを確かめる", "処理": "water 置物の有無と表示状態を変えて controller を作る",
#  "引数": [], "戻り値": []}
func test_controller_passes_water() -> void:
	var definition := {"id": "spring", "tag": "water", "x": 500, "y": 412, "width": 204}
	for case in [[[ObjectModel.new(definition)], true], [[], false], [[ObjectModel.new(definition.merged({"visible": false}))], false]]:
		var ghosts := [make_ghost(1.0, Vector2(300, 400)), make_ghost(1.0, Vector2(700, 300))]
		ConversationController.new(ghosts, [], 145.0, case[0])
		check((ghosts[0].bath_point != null) == case[1], "Water point follows the water object")


# {"責務": "全テストを実行して結果を表示する", "処理": "各テストを順に実行し、失敗数を表示して終了コードを返す",
#  "引数": [], "戻り値": []}
func run_tests() -> void:
	test_conditions()
	test_bath_and_watch()
	test_interrupts()
	test_busy_partner_does_not_watch()
	test_personality_difference()
	test_controller_passes_water()
	print("GODOT_GHOST_BATH_TESTS checks=", checks, " failures=", failures.size())
	quit(0 if failures.is_empty() else 1)
