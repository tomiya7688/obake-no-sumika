extends SceneTree

const ContentLoader = preload("res://scripts/content_loader.gd")
const GhostModel = preload("res://scripts/ghost_model.gd")
const MAX_STEP_RAD := 0.02
const FRAME := 1.0 / 60.0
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


# {"責務": "シード固定のおばけを動かし、1フレームあたりの傾きの変化の最大値を測る",
#  "処理": "指定秒数を1/60秒刻みで進め、フレーム間のangleの差(2π周期を同一視)の絶対値の最大と、旋回・宙返り・速度反転の回数を返す",
#  "引数": ["キャラクター定義", "乱数シード", "秒数"], "戻り値": ["max_step、turns、loops、reflections を持つ辞書"]}
func measure(definition: Dictionary, seed_value: int, seconds: float) -> Dictionary:
	var ghost := GhostModel.new(definition, Vector2(64, 64), Rect2(74, 80, 812, 446), Rect2(335, 348, 354, 168), seed_value)
	var result := {"max_step": 0.0, "turns": 0, "loops": 0, "reflections": 0}
	var was_turning := false
	var was_loop := false
	var previous := ghost.angle
	for frame in int(seconds * 60):
		var before := ghost.velocity  # 速度の向きが変わった回数(壁反射や旋回開始)の判定用
		ghost.step(FRAME)
		if ghost.turning and not was_turning:
			result.turns += 1
		if ghost.action == "loop" and not was_loop:
			result.loops += 1
		if before.x * ghost.velocity.x < 0 or (ghost.turning and not was_turning):
			result.reflections += 1
		was_turning = ghost.turning
		was_loop = ghost.action == "loop"
		result.max_step = maxf(result.max_step, absf(angle_difference(previous, ghost.angle)))
		previous = ghost.angle
	return result


# {"責務": "移動中のおばけの傾きが1フレームで急に変わらないことを確かめる",
#  "処理": "2体 x 複数シードで120秒ずつ動かし、傾きの最大変化量が閾値以下か、壁反射・旋回・宙返りが測定に含まれたかを確認する",
#  "引数": [], "戻り値": []}
func run_tests() -> void:
	var loader := ContentLoader.new()
	var root := ProjectSettings.globalize_path("res://").trim_suffix("/").get_base_dir()
	var data := loader.load_project(root)
	check(not data.is_empty(), "Shared source content loads: " + loader.error)
	var worst := 0.0
	var turns := 0
	var loops := 0
	var reflections := 0
	if not data.is_empty():
		for character in data.characters:
			for seed_value in [1, 7, 12345, 424242, 99991, 31337]:
				var result := measure(character.definition, seed_value, 120.0)
				worst = maxf(worst, result.max_step)
				turns += result.turns
				loops += result.loops
				reflections += result.reflections
	check(turns > 0 and loops > 0 and reflections > 0, "Measurement includes turns, loops and direction changes")
	check(worst <= MAX_STEP_RAD, "Tilt changes at most %.3f rad in one frame (worst %.5f)" % [MAX_STEP_RAD, worst])
	print("GODOT_GHOST_SWAY_TESTS max_step=", worst, " turns=", turns, " loops=", loops, " reflections=", reflections)
	print("GODOT_GHOST_SWAY_TESTS checks=", checks, " failures=", failures.size())
	quit(0 if failures.is_empty() else 1)
