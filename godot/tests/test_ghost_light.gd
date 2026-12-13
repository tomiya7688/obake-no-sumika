extends SceneTree

const GhostModel = preload("res://scripts/ghost_model.gd")
const FRAME := 1.0 / 60.0
const MOVEMENT := Rect2(0, 0, 960, 540)
const WATER := Rect2(0, 0, 0, 0)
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


# {"責務": "テスト用のキャラクター定義を作る", "処理": "行動の重みを省略できる定義の辞書を返す。weights が null なら behavior_weights を含めない",
#  "引数": ["行動の重み(null可)", "個性の値"], "戻り値": ["定義の辞書"]}
func definition(weights: Variant, personality: float) -> Dictionary:
	var result := {"id": "test", "display_name": "test", "native_facing": 1, "personality": personality, "start_position": [480, 270]}
	if weights != null:
		result["behavior_weights"] = weights
	return result


# {"責務": "指定の位置にテスト用のおばけを置く", "処理": "固定シードの GhostModel を作り、位置を指定の座標へ置き直す",
#  "引数": ["定義の辞書", "開始位置"], "戻り値": ["おばけのモデル"]}
func make_ghost(definition_value: Dictionary, start: Vector2) -> GhostModel:
	var ghost := GhostModel.new(definition_value, Vector2(64, 64), MOVEMENT, WATER, 4242)
	ghost.position = start
	return ghost


# {"責務": "光を当てたままおばけを進め、逃走の開始回数を数える",
#  "処理": "毎フレーム光の中心を渡して step する。fleeing が偽から真へ変わった回数を数え、一度逃走を始めた後で円の外へ出たかを記録する",
#  "引数": ["おばけのモデル", "光の中心", "秒数"], "戻り値": ["starts(開始回数)とescaped(一度始まった後に円の外へ出たか)を持つ辞書"]}
func run_light(ghost: GhostModel, center: Vector2, seconds: float) -> Dictionary:
	var result := {"starts": 0, "escaped": false}
	var was_fleeing := false
	for frame in int(seconds * 60):
		ghost.set_light(true, center)
		ghost.step(FRAME)
		if ghost.fleeing and not was_fleeing:
			result.starts += 1
		was_fleeing = ghost.fleeing
		if result.starts > 0 and ghost.position.distance_to(center) >= GhostModel.LIGHT_RADIUS:
			result.escaped = true
	return result


# {"責務": "光の外では反応しないことを確かめる", "処理": "光が遠い位置にある状態で5秒進め、逃走が始まらないことを確かめる",
#  "引数": [], "戻り値": []}
func test_no_reaction_outside_light() -> void:
	var ghost := make_ghost(definition({"flee": 100}, 1.0), Vector2(200, 200))
	var result := run_light(ghost, Vector2(700, 400), 5.0)
	check(result.starts == 0, "No reaction outside the light (starts %d)" % result.starts)


# {"責務": "入った瞬間に反応し、上限時間内に円の外へ出ることを確かめる",
#  "処理": "個性0.25・flee 100で円の中心寄りに置き、4秒進める。逃走の開始から終了までが1.2秒以内で、速さが半径÷1.2秒以上、終了時に円の外にいることを確かめる",
#  "引数": [], "戻り値": []}
func test_escape_within_time() -> void:
	var ghost := make_ghost(definition({"flee": 100}, 0.25), Vector2(480, 270))
	var center := Vector2(440, 270)
	var started := -1
	var ended := -1
	var speed_at_start := 0.0
	for frame in 240:
		ghost.set_light(true, center)
		ghost.step(FRAME)
		if ghost.fleeing and started < 0:
			started = frame
			speed_at_start = ghost.velocity.length()
		if started >= 0 and ended < 0 and not ghost.fleeing:
			ended = frame
	check(started >= 0, "Reacts on entering the light with flee 100")
	check(ended >= 0 and (ended - started) * FRAME <= GhostModel.FLEE_SECONDS + FRAME * 2, "Flee ends within 1.2 seconds (started %d, ended %d)" % [started, ended])
	check(speed_at_start >= GhostModel.LIGHT_RADIUS / GhostModel.FLEE_SECONDS - 0.01, "Flee speed is at least radius / 1.2 seconds (%.2f)" % speed_at_start)
	check(ghost.position.distance_to(center) >= GhostModel.LIGHT_RADIUS, "Ghost is outside the light when the flee ends")


# {"責務": "flee 0 のおばけは光に反応しないことを確かめる",
#  "処理": "光の中心をおばけの近くに置いて10秒進め、逃走が一度も始まらないことを確かめる",
#  "引数": [], "戻り値": []}
func test_flee_zero_never_reacts() -> void:
	var ghost := make_ghost(definition({"flee": 0}, 1.0), Vector2(480, 270))
	var result := run_light(ghost, Vector2(440, 270), 10.0)
	check(result.starts == 0, "flee 0 never reacts (starts %d)" % result.starts)


# {"責務": "円の中に残る間は再抽選しないことを確かめる",
#  "処理": "壁の角の近くに光を当て、6秒進める。一度逃走を始めた後で円の外へ出ていないなら、開始回数が1回のままであることを確かめる",
#  "引数": [], "戻り値": []}
func test_no_reroll_while_inside() -> void:
	var ghost := make_ghost(definition({"flee": 100}, 1.0), Vector2(40, 40))
	var result := run_light(ghost, Vector2(60, 60), 6.0)
	check(result.starts >= 1, "Reacts at the wall corner")
	check(result.escaped or result.starts == 1, "Does not re-roll while inside the light (starts %d)" % result.starts)


# {"責務": "会話・イベント中は反応しないことを確かめる",
#  "処理": "conversation_controlled を真にして光を当て、3秒進めても逃走が始まらないことを確かめる",
#  "引数": [], "戻り値": []}
func test_conversation_blocks() -> void:
	var ghost := make_ghost(definition({"flee": 100}, 1.0), Vector2(480, 270))
	ghost.conversation_controlled = true
	var result := run_light(ghost, Vector2(440, 270), 3.0)
	check(result.starts == 0, "No reaction during a conversation or event (starts %d)" % result.starts)


# {"責務": "flee が未指定なら既定の100%で反応することを確かめる",
#  "処理": "behavior_weights を持たない定義で光の中に置き、2秒以内に逃走が始まることを確かめる",
#  "引数": [], "戻り値": []}
func test_default_weight_is_100() -> void:
	var ghost := make_ghost(definition(null, 1.0), Vector2(480, 270))
	var result := run_light(ghost, Vector2(440, 270), 2.0)
	check(result.starts >= 1, "Missing flee weight defaults to 100 (starts %d)" % result.starts)


# {"責務": "flee が通常の行動の抽選に混ざらないことを確かめる",
#  "処理": "flee 100 のおばけを光なしで120秒進め、行動名が flee になったフレームが無いことを確かめる",
#  "引数": [], "戻り値": []}
func test_flee_not_picked_as_action() -> void:
	var ghost := make_ghost(definition({"flee": 100}, 1.0), Vector2(480, 270))
	var picked := false
	for frame in 120 * 60:
		ghost.set_light(false, Vector2.ZERO)
		ghost.step(FRAME)
		if ghost.action == "flee" or ghost.fleeing:
			picked = true
	check(not picked, "flee is not chosen as a normal action")


# {"責務": "逃げ終わった後、余韻の間はその場で浮いていることを確かめる",
#  "処理": "逃走が終わるまで進め、余韻の間は速度が0のままであることを確かめる",
#  "引数": [], "戻り値": []}
func test_afterglow_floats() -> void:
	var ghost := make_ghost(definition({"flee": 100}, 1.0), Vector2(480, 270))
	var center := Vector2(440, 270)
	var started := false
	for frame in 180:
		ghost.set_light(true, center)
		ghost.step(FRAME)
		if ghost.fleeing:
			started = true
		if started and not ghost.fleeing:
			break
	check(started, "Ghost starts fleeing before the afterglow check")
	var floated := true
	var frames := 0
	for frame in 40:
		ghost.set_light(false, center)
		ghost.step(FRAME)
		if ghost.afterglow > 0:
			frames += 1
			if ghost.velocity != Vector2.ZERO:
				floated = false
	check(frames > 0, "Afterglow lasts after the flee ends")
	check(floated, "Ghost floats in place during the afterglow")


# {"責務": "全テストを実行して結果を表示する", "処理": "各テストを順に実行し、失敗数を表示して終了コードを返す",
#  "引数": [], "戻り値": []}
func run_tests() -> void:
	test_no_reaction_outside_light()
	test_escape_within_time()
	test_flee_zero_never_reacts()
	test_no_reroll_while_inside()
	test_conversation_blocks()
	test_default_weight_is_100()
	test_flee_not_picked_as_action()
	test_afterglow_floats()
	print("GODOT_GHOST_LIGHT_TESTS checks=", checks, " failures=", failures.size())
	quit(0 if failures.is_empty() else 1)
