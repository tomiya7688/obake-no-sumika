extends SceneTree

const GhostModel = preload("res://scripts/ghost_model.gd")
const ConversationController = preload("res://scripts/conversation_controller.gd")
const FRAME := 1.0 / 60.0
const MOVEMENT := Rect2(0, 0, 960, 540)
const WATER := Rect2(0, 0, 0, 0)
const START := Vector2(300, 300)
const POINT := Vector2(450, 300)
var failures: Array[String] = []
var checks: int = 0


# {"責務": "テストを開始する", "処理": "次のアイドルで run_tests を呼ぶ", "引数": {}, "戻り値": []}
func _initialize() -> void:
	call_deferred("run_tests")


# {"責務": "条件を数え、失敗を記録する", "処理": "条件が偽なら失敗一覧へ追加してエラーを出す",
#  "引数": {"condition": "条件", "message": "失敗時のメッセージ"}, "戻り値": []}
func check(condition: bool, message: String) -> void:
	checks += 1
	if not condition:
		failures.append(message)
		push_error(message)


# {"責務": "テスト用のおばけを作る", "処理": "停止だけを選ぶ重みにし、startleの重みを指定して固定シードで置く。最初の待ち時間は0にする",
#  "引数": {"ghost_id": "ID", "personality": "個性の値", "startle": "startleの重み。nullなら省略"}, "戻り値": ["おばけのモデル"]}
func make_ghost(ghost_id: String, personality: float, startle: Variant = 100) -> GhostModel:
	var weights := {"stop": 1, "forward": 0, "turn": 0, "loop": 0, "dash": 0, "water_stop": 0, "seek_talk": 0, "bath": 0}
	if startle != null:
		weights["startle"] = startle
	var ghost := GhostModel.new({"id": ghost_id, "display_name": ghost_id, "native_facing": 1, "personality": personality, "start_position": [START.x, START.y], "behavior_weights": weights}, Vector2(64, 64), MOVEMENT, WATER, 4242)
	ghost.startle_cooldown = 0.0
	return ghost


# {"責務": "ポインターを渡しながら時間を進める", "処理": "毎フレーム set_pointer して step し、通った段階と台詞を順に記録する",
#  "引数": {"ghost": "おばけ", "seconds": "秒数", "point": "ポインター", "present": "居るか", "pressed": "押しているか"}, "戻り値": ["段階と台詞の記録"]}
func run(ghost: GhostModel, seconds: float, point: Vector2 = POINT, present: bool = true, pressed: bool = false) -> Dictionary:
	var phases: Array[String] = []
	var lines: Array[String] = []
	for frame in roundi(seconds / FRAME):
		ghost.set_pointer(present, point, pressed)
		ghost.step(FRAME)
		if ghost.startle_phase != "" and (phases.is_empty() or phases.back() != ghost.startle_phase):
			phases.append(ghost.startle_phase)
		if ghost.talk_text != "" and (lines.is_empty() or lines.back() != ghost.talk_text):
			lines.append(ghost.talk_text)
	return {"phases": phases, "lines": lines}


# {"責務": "指定の段階になるまで進める", "処理": "最大20秒 step する",
#  "引数": {"ghost": "おばけ", "phase": "待つ段階"}, "戻り値": ["到達したら真"]}
func run_to(ghost: GhostModel, phase: String) -> bool:
	for frame in 20 * 60:
		ghost.set_pointer(true, POINT, false)
		ghost.step(FRAME)
		if ghost.startle_phase == phase:
			return true
	return false


# {"責務": "きっかけの条件を確かめる", "処理": "静止の秒数、待ち時間、重み0と省略、ポインター無し、押下、遠すぎる距離で始まらないことを調べる",
#  "引数": {}, "戻り値": []}
func test_conditions() -> void:
	var ghost := make_ghost("kadoka", 0.92)
	check(run(ghost, GhostModel.STARTLE_STILL_SECONDS - 0.1).phases.is_empty(), "Not before the pointer has been still long enough")
	check(run(ghost, 0.3).phases == ["approach"], "Starts once the pointer is still")
	var early := make_ghost("kadoka", 0.92)
	early.startle_cooldown = GhostModel.STARTLE_FIRST_SECONDS
	check(run(early, 20.0).phases.is_empty(), "Not right after launch")
	check(run(make_ghost("kadoka", 0.92, 0), 10.0).phases.is_empty(), "Weight 0 never startles")
	check(run(make_ghost("kadoka", 0.92, null), 10.0).phases.is_empty(), "Missing weight keeps the old behaviour")
	check(run(make_ghost("kadoka", 0.92), 10.0, POINT, false).phases.is_empty(), "No pointer, no startle")
	check(run(make_ghost("kadoka", 0.92), 10.0, POINT, true, true).phases.is_empty(), "Not while a button is held")
	check(run(make_ghost("kadoka", 0.92), 10.0, Vector2(900, 300)).phases.is_empty(), "Not when the pointer is too far")
	var shaking := make_ghost("kadoka", 0.92)
	for index in 20:
		check(run(shaking, 0.5, POINT + Vector2(0, (index % 2) * 20)).phases.is_empty(), "A moving pointer is not still")
	for busy in ["conversation_controlled", "talk_request"]:
		var occupied := make_ghost("kadoka", 0.92)
		occupied.set(busy, true)
		check(not run(occupied, 10.0).phases.has("approach"), "Not while " + busy)


# {"責務": "ポインター無しでは乱数と位置が変わらないことを確かめる", "処理": "startleの重みだけが違う2匹を通常の重みで60秒進めて比べる",
#  "引数": {}, "戻り値": []}
func test_without_pointer_nothing_changes() -> void:
	var pair := []
	for startle in [null, 100]:
		var ghost := make_ghost("maru", 1.08, startle)
		ghost.weights.erase("forward")
		ghost.weights.erase("dash")
		for frame in 60 * 60:
			ghost.step(FRAME)
		pair.append(ghost)
	check(pair[0].position == pair[1].position and pair[0].rng.state == pair[1].rng.state, "Startle weight alone changes nothing")


# {"責務": "部屋の左右の端で、止まる位置がポインターに重ならないことを確かめる", "処理": "端寄りのポインターの外側におばけを置いて始め、止まる位置との隙間を調べる",
#  "引数": {}, "戻り値": []}
func test_room_edges() -> void:
	for case in [[Vector2(60, 300), Vector2(40, 300), 1.0], [Vector2(900, 300), Vector2(920, 300), -1.0]]:
		var ghost := make_ghost("kadoka", 0.92)
		ghost.position = case[1]
		ghost.action = "stop"
		ghost.velocity = Vector2.ZERO
		ghost.action_timer = 1000.0
		run(ghost, GhostModel.STARTLE_STILL_SECONDS + 0.1, case[0])
		var gap: float = (ghost.startle_goal.x - case[0].x) * case[2]
		check(ghost.is_startling() and is_equal_approx(gap, ghost.half_size.x + GhostModel.STARTLE_GAP), "Uses the other side at the wall (%.1f)" % gap)


# {"責務": "静止中の抽選は30秒に1回で、動かすとやり直せることを確かめる", "処理": "ごく小さい重みで静止させ、乱数の状態が30秒までは変わらず、30秒後と動かした後に変わることを調べる",
#  "引数": {}, "戻り値": []}
func test_reroll_interval() -> void:
	var ghost := make_ghost("kadoka", 0.92, 0.000001)
	ghost.action = "stop"
	ghost.velocity = Vector2.ZERO
	ghost.action_timer = 1000.0
	run(ghost, GhostModel.STARTLE_STILL_SECONDS + 0.2)
	var state := ghost.rng.state
	run(ghost, GhostModel.STARTLE_REROLL_SECONDS - 1.0)
	check(ghost.rng.state == state, "No second roll before the interval")
	run(ghost, 2.0)
	check(ghost.rng.state != state, "Rolls again while the pointer stays still")
	state = ghost.rng.state
	run(ghost, GhostModel.STARTLE_STILL_SECONDS + 0.2, POINT + Vector2(0, 20))
	check(ghost.rng.state != state, "Moving the pointer allows a roll after four still seconds")


# {"責務": "静止したまま眺めても驚かしが繰り返すことを確かめる", "処理": "同梱データと同じ重みの2匹を10分静止させ、回数・間隔・役を調べる",
#  "引数": {}, "戻り値": []}
func test_repeats_while_watching() -> void:
	var ghosts := [make_ghost("kadoka", 0.92, 15), make_ghost("maru", 1.08, 20)]
	var controller := ConversationController.new(ghosts, [], 145.0)
	var starts: Array[float] = []
	var actors := {}
	var was := [false, false]
	for frame in 600 * 60:
		for index in 2:
			var ghost: GhostModel = ghosts[index]
			ghost.set_pointer(true, POINT, false)
			ghost.step(FRAME)
			if ghost.is_startling() and not was[index]:
				starts.append(frame * FRAME)
				actors[ghost.id] = true
			was[index] = ghost.is_startling()
	check(controller.phase == "idle" and starts.size() >= 2, "Startles repeatedly while the pointer rests (%d)" % starts.size())
	var gap := INF
	for index in range(1, starts.size()):
		gap = minf(gap, starts[index] - starts[index - 1])
	check(gap >= GhostModel.STARTLE_COOLDOWN_SECONDS - 0.1, "At least the cooldown apart (%.1f)" % gap)
	check(actors.size() == 2, "Both ghosts take the role")


# {"責務": "流れと台詞と2匹の差を確かめる", "処理": "最後まで進めて段階の順・台詞・止まる位置・待ち時間・ための長さを調べる",
#  "引数": {}, "戻り値": []}
func test_flow() -> void:
	var ghost := make_ghost("kadoka", 0.92)
	var seen := run(ghost, 20.0)
	check(seen.phases == ["approach", "charge", "boo", "end"], "Approach, charge, boo, end: %s" % str(seen.phases))
	check(seen.lines == GhostModel.STARTLE_LINES["kadoka"], "Kadoka's lines: %s" % str(seen.lines))
	check(not ghost.is_startling() and ghost.talk_text == "" and ghost.action == "stop", "Returns to free actions")
	check(ghost.position.distance_to(POINT + Vector2(-52, 0)) < 4.0, "Stops beside the pointer")
	check(ghost.startle_cooldown > 60 and run(ghost, 10.0, POINT + Vector2(0, 30)).phases.is_empty(), "Cooldown after a startle")
	var lively := make_ghost("maru", 1.08)
	check(run(lively, 20.0).lines == GhostModel.STARTLE_LINES["maru"], "Maru's lines")
	check(ghost.startle_charge_seconds() > lively.startle_charge_seconds() + 0.2, "Kadoka charges longer")
	var rushes := 0
	var close := 0
	var calm_rushes := 0
	for seed_offset in 60:
		for personality in [0.92, 1.08]:
			var sample := make_ghost("maru", personality)
			sample.rng.seed = seed_offset
			run(sample, GhostModel.STARTLE_STILL_SECONDS + 0.1)
			if personality > 1:
				rushes += int(sample.startle_rush)
				close += int(sample.startle_goal.distance_to(POINT) < 1.0)
			else:
				calm_rushes += int(sample.startle_rush) + int(sample.startle_goal.distance_to(POINT) < 1.0)
	check(rushes > 0 and rushes < 60 and close > 0 and close < 60 and calm_rushes == 0, "Only the hasty one sometimes rushes (%d, %d, %d)" % [rushes, close, calm_rushes])


# {"責務": "見た目の拡縮と上下を確かめる", "処理": "ためで縮み、booで大きく跳ね、終われば等倍に戻ることを調べる",
#  "引数": {}, "戻り値": []}
func test_look() -> void:
	var ghost := make_ghost("kadoka", 0.92)
	ghost.bob_height = 0.0
	check(run_to(ghost, "charge"), "Reaches the charge")
	run(ghost, 0.3)
	check(ghost.startle_scale().y < 0.85 and ghost.draw_position().y > ghost.position.y, "Crouches while charging")
	check(run_to(ghost, "boo"), "Reaches the boo")
	run(ghost, 0.2)
	check(ghost.startle_scale().y > 1.25 and ghost.draw_position().y < ghost.position.y - 10, "Pops up at the boo")
	run(ghost, 5.0)
	check(ghost.startle_scale() == Vector2.ONE and ghost.draw_position() == ghost.position, "Back to normal size")


# {"責務": "中断を確かめる", "処理": "各段階で移動・消失・押下・クリック・会話を起こし、やめて台詞が残らないことを調べる",
#  "引数": {}, "戻り値": []}
func test_interrupts() -> void:
	for phase in ["approach", "charge", "boo"]:
		for kind in ["move", "leave", "press", "click", "talk", "partner_talk", "light"]:
			var ghost := make_ghost("kadoka", 0.92)
			var other := make_ghost("maru", 1.08, 0)
			ghost.partner = weakref(other)
			other.partner = weakref(ghost)
			check(run_to(ghost, phase), "Reaches " + phase)
			var point := POINT + Vector2(0, 80) if kind == "move" else POINT
			if kind == "click":
				ghost.go_to(Vector2(100, 100))
			if kind == "talk":
				ghost.conversation_controlled = true
			if kind == "partner_talk":
				other.conversation_controlled = true
			if kind == "light":
				ghost.set_light(true, ghost.position)
			ghost.set_pointer(kind != "leave", point, kind == "press")
			ghost.step(FRAME)
			if kind == "move" and phase == "boo":
				check(ghost.is_startling(), "Moving after the boo lets it finish")
				continue
			check(not ghost.is_startling() and ghost.talk_text == "", "%s stops the %s" % [kind, phase])
			check(ghost.startle_scale() == Vector2.ONE, "Normal size after " + kind)
			if kind == "light":
				check(ghost.fleeing, "The light makes it flee")


# {"責務": "2匹の関係を確かめる", "処理": "片方が始めると相手は始めず会話も誘わないこと、会話の後の停止の間は始めないことを調べる",
#  "引数": {}, "戻り値": []}
func test_pair() -> void:
	var first := make_ghost("kadoka", 0.92)
	var second := make_ghost("maru", 1.08)
	var controller := ConversationController.new([first, second], [], 145.0)
	var both := false
	for frame in 20 * 60:
		for ghost in [first, second]:
			ghost.set_pointer(true, POINT, false)
			ghost.step(FRAME)
		both = both or (first.is_startling() and second.is_startling())
	check(not both and second.startle_cooldown > 60, "Only one ghost startles")
	first.startle_cooldown = 0.0
	controller.cancel()
	check(run(first, 1.5).phases.is_empty() and first.startle_cooldown > 0, "Not during the stop after a conversation")


# {"責務": "画面側の配線を確かめる", "処理": "実シーンで、入力前は居ない扱い、マウス移動で居る扱い、押下の記録、窓の外で解除、自動実行中は居ない扱いを調べる",
#  "引数": {}, "戻り値": []}
func test_main_wiring() -> void:
	var game := (load("res://main.tscn") as PackedScene).instantiate()
	get_root().add_child(game)
	game.set_process(false)
	game.set_pointer_inside(false)
	game.set_pointer_inside(true)
	check(not game.pointer_present(Vector2(400, 300)), "No human before a real mouse input")
	var motion := InputEventMouseMotion.new()
	motion.position = get_root().get_final_transform() * Vector2(400, 300)
	get_root().push_input(motion)
	check(game.pointer_present(game.pointer_world_position()), "A moved mouse is a human")
	game._process(FRAME)
	check(game.ghosts[0].pointer_present and game.ghosts[1].pointer_present, "Ghosts receive the pointer")
	var press := InputEventMouseButton.new()
	press.button_index = MOUSE_BUTTON_RIGHT
	press.pressed = true
	press.position = motion.position
	get_root().push_input(press)
	check(game.pointer_pressed, "A held button is remembered")
	press.button_index = MOUSE_BUTTON_LEFT
	get_root().push_input(press)
	press.pressed = false
	get_root().push_input(press)
	check(game.pointer_pressed, "Releasing the left button keeps the held right button")
	press.button_index = MOUSE_BUTTON_RIGHT
	get_root().push_input(press)
	check(not game.pointer_pressed, "Releasing every button clears it")
	press.pressed = true
	get_root().push_input(press)
	game.test_frames = 900
	check(not game.pointer_present(Vector2(400, 300)), "Automated runs have no human")
	game.test_frames = 0
	game.set_pointer_inside(false)
	check(not game.pointer_present(Vector2(400, 300)) and not game.pointer_pressed, "Leaving the window removes the human")
	game.ghosts[0].startle_phase = "boo"
	game.ghosts[0].startle_elapsed = 0.2
	game.refresh_views()
	check(game.views[0].scale.y > 1.25, "The view pops with the model")
	game.free()


# {"責務": "全テストを実行して結果を表示する", "処理": "各テストを順に実行し、失敗数を表示して終了コードを返す",
#  "引数": {}, "戻り値": []}
func run_tests() -> void:
	test_conditions()
	test_without_pointer_nothing_changes()
	test_room_edges()
	test_reroll_interval()
	test_repeats_while_watching()
	test_flow()
	test_look()
	test_interrupts()
	test_pair()
	test_main_wiring()
	print("GODOT_GHOST_STARTLE_TESTS checks=", checks, " failures=", failures.size())
	quit(0 if failures.is_empty() else 1)
