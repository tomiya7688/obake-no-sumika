extends RefCounted
## Simulation only: no scene, texture, window, file writes, or shared RNG.

const ACTIONS := ["stop", "forward", "turn", "loop", "dash", "water_stop", "seek_talk", "bath"]
var id: String
var display_name: String
var native_facing: int
var personality: float
var weights: Dictionary
var carry_style: String
var rng := RandomNumberGenerator.new()
var position: Vector2
var velocity := Vector2.ZERO
var heading := Vector2.RIGHT
var facing: int = 1
var half_size: Vector2
var bounds: Rect2
var movement_area: Rect2 # 部屋の移動範囲。体の大きさが変わったら bounds をここから作り直す
var water: Rect2
var action: String = "forward"
var action_timer: float
var elapsed: float = 0.0
var bob_phase: float
var bob_speed: float
var bob_height: float
var turning: bool = false
var turn_elapsed: float = 0.0
var turn_target: int = 1
var turn_scale: float = 1.0
var pending_velocity := Vector2.ZERO
var loop_elapsed: float = 0.0
var loop_duration: float = 7.0
var loop_start := Vector2.ZERO
var loop_radius := Vector2(70, 88)
var loop_travel: float = 150.0
var angle: float = 0.0
var loop_angle_offset: float = 0.0 # 宙返り開始時の傾き。宙返り開始後LOOP_CARRY_SECONDSで滑らかに消える
const SWAY_TAU := 0.16 # 傾きが目標へ追従する時定数(秒)
const LOOP_CARRY_SECONDS := 1.4 # 宙返り開始時の傾きが消えるまでの秒数(最短の宙返りの1/4周より短い)
const SWAY_SNAP := 0.0005 # これ未満の傾きは目標と同一視して正確に揃える(約0.03度)
const LIGHT_RADIUS := 80.0 # 光の円の半径(px)。main.gd の描画も同じ値を使う
const FLEE_SECONDS := 1.2 # 光から逃げる上限の秒数
const AFTERGLOW_SECONDS := 0.8 # 逃げ終わった後、その場で浮いて待つ秒数
var light_on: bool = false # 右ボタンのライトが出ているか
var light_center := Vector2.ZERO # ライトの中心(部屋の座標)
var light_inside: bool = false # 今の光の円の中にいて、入った瞬間の抽選を済ませたか
var fleeing: bool = false # 光から逃げている最中か
var flee_elapsed: float = 0.0 # 逃走を始めてからの秒数
var flee_velocity := Vector2.ZERO # 逃走の速度。壁に当たると成分を反転する
var afterglow: float = 0.0 # 逃走後に浮いて待つ残りの秒数
const BATH_FIRST_SECONDS := 60.0 # 起動してから最初に水浴びできるまでの秒数(乱数は使わない)
const BATH_COOLDOWN_SECONDS := 240.0 # 一度水浴びに向かってから次に向かえるまでの秒数(「1日1回」の代わり)
const BATH_SECONDS := 6.0 # 水浴びの基準の秒数。personalityの2乗で割る
const WATCH_SECONDS := 3.0 # 相手の水浴びを眺める基準の秒数。personalityの2乗で割る
const BATH_DIP := 6.0 # 水浴び中に体が沈む深さ(px)
var bath_point: Variant = null # 水場の置物に浴びに行く位置。置物が無ければnull
var bath_cooldown: float = BATH_FIRST_SECONDS
var bathing: bool = false # 水場で浴びている最中か
var bath_elapsed: float = 0.0
var bath_count: int = 0 # 浴び始めた回数。相手が同じ水浴びを2回眺めないために使う
var watching: bool = false # 相手の水浴びを眺めているか
var watch_elapsed: float = 0.0
var watched_bath: int = 0 # 最後に眺めた相手の水浴びの番号
const STARTLE_FIRST_SECONDS := 30.0 # 起動してから最初に驚かせるまでの秒数(乱数は使わない)
const STARTLE_COOLDOWN_SECONDS := 90.0 # 1回驚かし始めてから、2匹とも次を始められない秒数
const STARTLE_STILL_SECONDS := 4.0 # ポインターがこの秒数ほぼ動かないと「にんげんが油断している」とみなす
const STARTLE_REROLL_SECONDS := 30.0 # 静止が続く時に、抽選し直すまでの秒数
const STARTLE_STILL_TOLERANCE := 6.0 # 静止とみなすポインターのぶれ(px)
const STARTLE_ABORT_DISTANCE := 40.0 # 近づく途中とためで、ポインターがこれ以上動いたらやめる(px)
const STARTLE_RANGE := 320.0 # 近づき始める最大の距離(px)
const STARTLE_REACH := 150.0 # 部屋の端で、止まる位置がポインターからこれ以上離れるなら始めない(px)
const STARTLE_GAP := 20.0 # ポインターの横で止まる時の、体の端との隙間(px)
const STARTLE_SPEED := 45.0 # そっと近づく速さ。personalityを掛ける
const STARTLE_APPROACH_LIMIT := 9.0 # 近づく移動の打ち切り秒数
const STARTLE_CHARGE_SECONDS := 0.5 # ためる基準の秒数。personalityの4乗で割る
const STARTLE_BOO_SECONDS := 1.6 # 「ばあ！」を出して反応を待つ秒数
const STARTLE_POP_SECONDS := 0.4 # そのうち大きく跳ねる秒数
const STARTLE_POP_HEIGHT := 18.0 # 跳ねる高さ(px)
const STARTLE_END_SECONDS := 1.8 # 終わりのひとことを出して止まる秒数
const STARTLE_LINES := {"kadoka": ["ばあ。", "…こわくない、ね"], "maru": ["ばあ！なのだ！", "びっくりしたのだ？"]}
const STARTLE_DEFAULT_LINES := ["ばあ！", "…"]
var pointer_present: bool = false # ポインター(にんげん)が部屋の中にいるか
var pointer_pressed: bool = false # マウスのボタンを押しているか
var pointer_point := Vector2.ZERO # ポインターの位置(部屋の座標)
var pointer_anchor := Vector2.ZERO # 静止を測る基準の位置
var pointer_still: float = 0.0 # ポインターがほぼ動いていない秒数
var startle_reroll: float = 0.0 # 静止が続いている時、次に抽選できるまでの残り秒数
var startle_cooldown: float = STARTLE_FIRST_SECONDS
var startle_phase: String = "" # ""、approach、charge、boo、end
var startle_elapsed: float = 0.0
var startle_goal := Vector2.ZERO # 近づいて止まる位置
var startle_origin := Vector2.ZERO # 驚かし始めた時のポインターの位置
var startle_rush: bool = false # ためずに飛び出すか
var target: Variant = null
var navigation_action: String = "click_move"
var navigation_speed: float = 75
var partner: WeakRef = null
var conversation_available: bool = false
var conversation_controlled: bool = false
var talk_request: bool = false
var talk_cooldown: float
var talk_text: String = ""
var bubble_y_offset: float


# {"責務": "定義と体の大きさから、1匹の初期状態を作る",
#  "処理": "定義の値と移動範囲を設定し、IDと基準の種から自分専用の乱数を作って最初の動きを決める",
#  "引数": {"definition": "キャラクター定義", "size": "表示する大きさ", "movement": "部屋の移動範囲", "water_zone": "水場の範囲", "base_seed": "基準の乱数の種"}, "戻り値": []}
func _init(definition: Dictionary, size: Vector2, movement: Rect2, water_zone: Rect2, base_seed: int) -> void:
	id = definition.id
	personality = float(definition.personality)
	movement_area = movement
	set_size(size)
	set_appearance(definition)
	water = water_zone
	position = clamp_position(Vector2(definition.start_position[0], definition.start_position[1]))
	# Stable ID-derived seeds; order and the partner's random draws cannot affect us.
	var seed_value := base_seed & 0x7fffffff
	for index in id.length():
		seed_value = (seed_value * 31 + id.unicode_at(index)) & 0x7fffffff
	rng.seed = seed_value
	heading = random_heading()
	facing = 1 if heading.x >= 0 else -1
	velocity = heading * rng.randf_range(22, 39) * personality
	action_timer = rng.randf_range(1.5, 6)
	bob_phase = rng.randf_range(0, TAU)
	bob_speed = rng.randf_range(0.17, 0.29) * personality
	bob_height = rng.randf_range(3.5, 6.5)
	talk_cooldown = rng.randf_range(3, 9)


# {"責務": "定義のうち、そのまま置き換えられる値を反映する",
#  "処理": "表示名・元の向き・行動の重み・持ち方・吹き出しの高さを設定する",
#  "引数": {"definition": "キャラクター定義"}, "戻り値": []}
func set_appearance(definition: Dictionary) -> void:
	display_name = definition.display_name
	native_facing = int(definition.native_facing)
	weights = definition.get("behavior_weights", {}).duplicate()
	carry_style = definition.get("carry_style", "hands")
	bubble_y_offset = float(definition.get("bubble_y_offset", 0))


# {"責務": "体の大きさから当たりの半分と移動範囲を作る",
#  "処理": "移動範囲を体の分だけ内側へ縮める",
#  "引数": {"size": "表示する大きさ"}, "戻り値": []}
func set_size(size: Vector2) -> void:
	half_size = size * 0.5
	bounds = movement_area.grow_individual(-half_size.x, -half_size.y - 7, -half_size.x, -half_size.y - 7)


# {"責務": "体の大きさが変わった時に、位置と目的地を新しい範囲へ収める",
#  "処理": "大きさと範囲を作り直し、目的地と驚かしの目標を収める。宙返り中の位置は loop_start から計算するので触らず、終わってからの通常移動に任せる",
#  "引数": {"size": "表示する大きさ"}, "戻り値": []}
func resize(size: Vector2) -> void:
	set_size(size)
	if action != "loop":
		position = clamp_position(position)
	if target != null:
		target = clamp_position(target)
	startle_goal = clamp_position(startle_goal)


# {"責務": "読み直した部屋の移動範囲と水場を反映する",
#  "処理": "範囲と水場を差し替え、resize と同じ収め方をする（宙返り中の位置は触らず、目的地と驚かしの目標は収める）。乱数は使わない",
#  "引数": {"movement": "部屋の移動範囲", "water_zone": "水場の範囲"}, "戻り値": []}
func set_room(movement: Rect2, water_zone: Rect2) -> void:
	movement_area = movement
	water = water_zone
	resize(half_size * 2)


# {"責務": "起動中に読み直したキャラクター定義を反映する",
#  "処理": "位置・向き・行動・乱数は変えない。浮く速さは乱数を引き直さず personality の比で変え、上下の位置が飛ばないよう位相を合わせる。start_position は使わない",
#  "引数": {"definition": "キャラクター定義"}, "戻り値": []}
func apply_definition(definition: Dictionary) -> void:
	set_appearance(definition)
	var next := float(definition.personality)
	var old_speed := bob_speed
	bob_speed *= next / personality
	bob_phase += elapsed * TAU * (old_speed - bob_speed)
	personality = next


# {"責務": "水浴びの行き先を設定する",
#  "処理": "行き先を範囲に収めて覚え、移動中なら目的地も合わせる。水場が無くなった時に水浴びへ移動中なら、その移動をやめる。乱数は使わない",
#  "引数": {"point": "水場の上の位置。水場が無ければnull"}, "戻り値": []}
func set_bath_point(point: Variant) -> void:
	bath_point = null if point == null else clamp_position(point)
	if target == null or navigation_action != "bath_move":
		return
	if bath_point != null:
		target = bath_point
		return
	target = null
	action = "stop"
	action_timer = 1.0
	velocity = Vector2.ZERO
	pending_velocity = Vector2.ZERO


func clamp_position(point: Vector2) -> Vector2:
	return Vector2(clampf(point.x, bounds.position.x, bounds.end.x), clampf(point.y, bounds.position.y, bounds.end.y))


func random_heading() -> Vector2:
	var direction: float
	if rng.randf() < 0.78:
		direction = (0.0 if rng.randf() < 0.5 else PI) + rng.randf_range(-0.38, 0.38)
	else:
		direction = rng.randf_range(0, TAU)
	return Vector2.from_angle(direction)


func random_speed() -> float:
	return (rng.randf_range(7, 15) if rng.randf() < 0.28 else rng.randf_range(17, 38)) * personality


func set_velocity(next: Vector2) -> void:
	heading = next.normalized() if next.length_squared() > 0 else heading
	var next_facing := 1 if heading.x >= 0 else -1
	if next_facing != facing:
		turning = true
		turn_elapsed = 0.0
		turn_target = next_facing
		pending_velocity = next
		velocity = Vector2.ZERO
	else:
		velocity = next


# {"責務": "宙返りを開始できるか判定して開始する",
#  "処理": "余白が足りれば宙返りの軌道を乱数で決め、開始時の傾きを引き継ぎ用に保存する",
#  "引数": [], "戻り値": ["開始できたらtrue"]}
func begin_loop() -> bool:
	var room_ahead := (bounds.end.x - position.x) if facing > 0 else (position.x - bounds.position.x)
	var room_above := position.y - bounds.position.y
	if turning or room_ahead < 175 or room_above < 164:
		return false
	loop_elapsed = 0
	loop_duration = rng.randf_range(5.8, 8.2)
	loop_start = position
	loop_angle_offset = angle
	loop_travel = minf(rng.randf_range(135, 175), room_ahead - 8)
	loop_radius = Vector2(rng.randf_range(62, 78), minf(rng.randf_range(78, 98), (room_above - 4) * 0.5))
	action = "loop"
	velocity = Vector2.ZERO
	return true


# {"責務": "次の通常行動を重み付きで選んで始める",
#  "処理": "今選べる行動だけを重みで抽選する。bath は水場の置物があり、待ち時間が明け、相手が会話中でも水浴び中でもない時だけ候補にする",
#  "引数": [], "戻り値": []}
func choose_action() -> void:
	var other: Variant = partner.get_ref() if partner != null else null
	var available: Array[String] = []
	var chances: Array[float] = []
	var total := 0.0
	var defaults := {"stop": 2.0 if personality < 1 else 1.0, "forward": 4.0, "turn": 1.0, "loop": 1.0, "dash": 2.0 if personality < 1 else 3.0, "water_stop": 2.0, "seek_talk": 2.0, "bath": 2.0}
	for candidate in ACTIONS:
		if candidate == "water_stop" and not water.has_point(position):
			continue
		if candidate == "seek_talk" and (not conversation_available or other == null or talk_cooldown > 0 or other.talk_cooldown > 0 or other.conversation_controlled or other.target != null or other.is_bathing() or other.is_startling()):
			continue
		if candidate == "bath" and (bath_point == null or bath_cooldown > 0 or (other != null and (other.conversation_controlled or other.is_bathing() or other.is_startling()))):
			continue
		var weight := float(weights.get(candidate, defaults[candidate]))
		if weight > 0:
			available.append(candidate)
			chances.append(weight)
			total += weight
	if available.is_empty():
		action = "stop"
		action_timer = 2.0
		velocity = Vector2.ZERO
		return
	var roll := rng.randf() * total
	var selected: String = available.back()
	for index in available.size():
		roll -= chances[index]
		if roll <= 0:
			selected = available[index]
			break
	if selected == "loop":
		if begin_loop():
			return
		selected = "forward"
	if selected == "bath":
		bath_cooldown = BATH_COOLDOWN_SECONDS
		go_to(bath_point, "bath_move", 52)
		action = "bath_move"
		return
	action = selected
	if action == "seek_talk":
		talk_request = true
		velocity = Vector2.ZERO
		action_timer = 1.0
		return
	if action in ["stop", "water_stop"]:
		velocity = Vector2.ZERO
		if action == "water_stop":
			action_timer = rng.randf_range(2.5, 6.5)
		else:
			action_timer = rng.randf_range(1.1, 5.2) if personality < 1 else rng.randf_range(0.35, 2.8)
		return
	var speed := random_speed()
	if action == "dash":
		speed = rng.randf_range(110, 160) * personality
	if action == "turn":
		heading = random_heading()
	set_velocity(heading * speed)
	action_timer = rng.randf_range(0.65, 1.7) if action == "dash" else rng.randf_range(1.4, 7.5)


# {"責務": "ライトの状態を受け取る",
#  "処理": "右ボタンのライトが出ているかと中心を保存する。反応の判定は次のstepで行う",
#  "引数": ["ライトが出ているか", "ライトの中心(部屋の座標)"], "戻り値": []}
func set_light(active: bool, center: Vector2) -> void:
	light_on = active
	light_center = center


# {"責務": "光の円へ入った瞬間に反応するかを抽選する",
#  "処理": "逃走中・余韻中・会話やイベント中は抽選しない。flee の重み(未指定は100)を反応する確率(%)として抽選し、当たれば逃走を始める",
#  "引数": [], "戻り値": []}
func react_to_light() -> void:
	if fleeing or afterglow > 0 or conversation_controlled:
		return
	var chance := float(weights.get("flee", 100))
	if rng.randf() * 100.0 >= chance:
		return
	start_flee()


# {"責務": "光の中心から離れる向きへ逃走を始める",
#  "処理": "進行中の行動・驚かし・水浴び・眺め・旋回・目的地を中断し、dashの速さと半径÷逃走秒数の大きい方の速さで動く。向きは旋回せず即座に切り替える",
#  "引数": {}, "戻り値": []}
func start_flee() -> void:
	cancel_startle()
	bathing = false
	watching = false
	var away := position - light_center
	if away.length_squared() < 0.0001:
		away = Vector2(facing, 0)
	var speed := maxf(rng.randf_range(110, 160) * personality, LIGHT_RADIUS / FLEE_SECONDS)
	flee_velocity = away.normalized() * speed
	fleeing = true
	flee_elapsed = 0.0
	action = "flee"
	target = null
	turning = false
	turn_scale = 1.0
	pending_velocity = Vector2.ZERO
	heading = flee_velocity.normalized()
	facing = 1 if flee_velocity.x >= 0 else -1


# {"責務": "逃走を終えて余韻に入る",
#  "処理": "逃走を止め、余韻の秒数を設定する。速度を0にして、余韻が終わるまで通常の行動を選ばない",
#  "引数": [], "戻り値": []}
func end_flee() -> void:
	fleeing = false
	afterglow = AFTERGLOW_SECONDS
	action = "stop"
	action_timer = 0.0
	velocity = Vector2.ZERO


# {"責務": "逃走の1フレームを進める",
#  "処理": "反転前の計算で壁に当たるか判定し、当たった成分の速度を反転する。反転後の速度で次の位置を計算し直して部屋の範囲に収める。円の外に出るか上限秒数に達したら逃走を終える",
#  "引数": ["経過秒数"], "戻り値": []}
func step_flee(delta: float) -> void:
	flee_elapsed += delta
	# 壁判定は反転前の位置で行う（従来どおり）
	var next := position + flee_velocity * delta
	if next.x < bounds.position.x or next.x > bounds.end.x:
		flee_velocity.x *= -1
	if next.y < bounds.position.y or next.y > bounds.end.y:
		flee_velocity.y *= -1
	# 反転後の速度で位置を進め直し、端で止まらないようにする
	next = position + flee_velocity * delta
	position = clamp_position(next)
	velocity = flee_velocity
	facing = 1 if flee_velocity.x >= 0 else -1
	follow_angle(deg_to_rad(clampf(velocity.x * 0.08, -5.5, 5.5)), delta)
	if flee_elapsed >= FLEE_SECONDS or position.distance_to(light_center) >= LIGHT_RADIUS:
		end_flee()


# {"責務": "光の円に入ったかを調べ、入った瞬間だけ反応を抽選する",
#  "処理": "円の中にいて、前フレームまで外だった時だけ react_to_light を呼ぶ。円の外へ出たら次の入場に備えてリセットする。円の中に残る間は再抽選しない",
#  "引数": [], "戻り値": []}
func update_light_state() -> void:
	var inside := light_on and position.distance_to(light_center) < LIGHT_RADIUS
	if inside and not light_inside:
		light_inside = true
		react_to_light()
	elif not inside:
		light_inside = false


# {"責務": "水浴びに向かっているか浴びているかを返す",
#  "処理": "浴びている、または行き先が水浴びの移動である間は真",
#  "引数": [], "戻り値": ["水浴びの途中なら真"]}
func is_bathing() -> bool:
	return bathing or (target != null and navigation_action == "bath_move")


# {"責務": "水場で水浴びを始める",
#  "処理": "その場で止まり、経過を0にして水浴びの番号を進める",
#  "引数": [], "戻り値": []}
func start_bath() -> void:
	bathing = true
	bath_elapsed = 0.0
	bath_count += 1
	action = "bath"
	velocity = Vector2.ZERO
	pending_velocity = Vector2.ZERO


# {"責務": "水浴びの長さを返す", "処理": "personalityが低いほど長くゆっくり浴びる",
#  "引数": [], "戻り値": ["秒数"]}
func bath_seconds() -> float:
	return BATH_SECONDS / (personality * personality)


# {"責務": "水浴びの1フレームを進める",
#  "処理": "体を左右に揺らす。速さと振れ幅はpersonalityの3乗に比例する。規定の秒数で終える",
#  "引数": {"delta": "経過秒数"}, "戻り値": []}
func step_bath(delta: float) -> void:
	bath_elapsed += delta
	var vigor := personality * personality * personality
	angle = sin(bath_elapsed * TAU * 1.8 * vigor) * deg_to_rad(6.0 * vigor)
	if bath_elapsed >= bath_seconds():
		bathing = false
		rest_after_bath()


# {"責務": "相手の水浴びを眺め始められるか調べて始める",
#  "処理": "手が空いていて、相手がまだ眺めていない水浴びをしていれば、止まって相手の方を向く。乱数は使わない",
#  "引数": [], "戻り値": []}
func update_watching() -> void:
	var other: Variant = partner.get_ref() if partner != null else null
	if other == null or not other.bathing or other.bath_count == watched_bath:
		return
	if conversation_controlled or talk_request or target != null or action == "loop" or turning:
		return
	watched_bath = other.bath_count
	watching = true
	watch_elapsed = 0.0
	action = "watch_bath"
	face_toward(1 if other.position.x >= position.x else -1)


# {"責務": "眺めている間の1フレームを進める",
#  "処理": "その場に留まる。personalityが1より大きいとそわそわ揺れる。時間切れか相手が浴び終えたら終える",
#  "引数": {"delta": "経過秒数"}, "戻り値": []}
func step_watching(delta: float) -> void:
	watch_elapsed += delta
	velocity = Vector2.ZERO
	var restless := deg_to_rad(40.0 * maxf(0.0, personality - 1.0))
	angle = sin(watch_elapsed * TAU * 1.5) * restless
	var other: Variant = partner.get_ref()
	if watch_elapsed >= WATCH_SECONDS / (personality * personality) or not other.bathing:
		watching = false
		rest_after_bath()


# {"責務": "水浴びや眺めを終えて少し休む",
#  "処理": "停止にして短い待ち時間を置く。乱数は使わない",
#  "引数": [], "戻り値": []}
func rest_after_bath() -> void:
	action = "stop"
	action_timer = 1.5


# {"責務": "ポインター(にんげん)の状態を受け取る",
#  "処理": "いるか・押しているか・位置を保存する。いない、押した、大きくぶれた時は静止の秒数を0に戻し、4秒静止すればすぐ抽選できるようにする。秒数を進めるのはstep",
#  "引数": {"present": "部屋の中にいるか", "point": "部屋の座標", "pressed": "マウスのボタンを押しているか"}, "戻り値": []}
func set_pointer(present: bool, point: Vector2, pressed: bool) -> void:
	pointer_present = present
	pointer_pressed = pressed
	pointer_point = point
	if not present or pressed or point.distance_to(pointer_anchor) > STARTLE_STILL_TOLERANCE:
		pointer_anchor = point
		pointer_still = 0.0
		startle_reroll = 0.0


# {"責務": "驚かしの途中かを返す",
#  "処理": "段階が空でなければ途中",
#  "引数": {}, "戻り値": ["途中なら真"]}
func is_startling() -> bool:
	return startle_phase != ""


# {"責務": "条件がそろえば驚かしを始める",
#  "処理": "手が空いていてポインターが静止している時だけ、静止中は30秒に1回まで、startleの重み(%、未指定は0)で抽選する。部屋の端で止まる位置がポインターに重なる時は、隙間が取れる反対側に止まる。当たれば2匹とも待ち時間に入る。条件がそろわない間は乱数を使わない",
#  "引数": {}, "戻り値": ["始めたら真"]}
func try_startle() -> bool:
	if startle_cooldown > 0 or startle_reroll > 0 or not pointer_present or pointer_pressed or light_on or pointer_still < STARTLE_STILL_SECONDS:
		return false
	var chance := float(weights.get("startle", 0))
	if chance <= 0 or conversation_controlled or talk_request or target != null or afterglow > 0 or turning:
		return false
	if action not in ["stop", "forward", "turn", "dash", "water_stop"]:
		return false
	var other: Variant = partner.get_ref() if partner != null else null
	if other != null and (other.conversation_controlled or other.talk_request or other.is_bathing() or other.is_startling()):
		return false
	var side := 1.0 if position.x >= pointer_point.x else -1.0
	var offset := half_size.x + STARTLE_GAP
	var goal := clamp_position(pointer_point + Vector2(side * offset, 0))
	# 部屋の端で押し戻されて体がポインターに重なるなら、隙間が取れる反対側を使う。
	if absf(goal.x - pointer_point.x) < half_size.x:
		var opposite := clamp_position(pointer_point - Vector2(side * offset, 0))
		if absf(opposite.x - pointer_point.x) >= offset - 0.5:
			goal = opposite
	if goal.distance_to(pointer_point) > STARTLE_REACH or position.distance_to(goal) > STARTLE_RANGE:
		return false
	startle_reroll = STARTLE_REROLL_SECONDS
	if rng.randf() * 100.0 >= chance:
		return false
	# せっかちなほど、近づき過ぎたり、ためずに飛び出したりする。
	var haste := clampf((personality - 1.0) * 4.0, 0.0, 1.0)
	if rng.randf() < haste:
		goal = clamp_position(pointer_point)
	startle_rush = rng.randf() < haste
	startle_goal = goal
	startle_origin = pointer_point
	startle_phase = "approach"
	startle_elapsed = 0.0
	startle_cooldown = STARTLE_COOLDOWN_SECONDS
	if other != null:
		other.startle_cooldown = maxf(other.startle_cooldown, STARTLE_COOLDOWN_SECONDS)
	action = "startle"
	velocity = Vector2.ZERO
	return true


# {"責務": "驚かしをやめるべきかを返す",
#  "処理": "会話・移動の指示・光・クリック・ポインターが消えた時は真。近づく途中とためでは、ポインターが大きく動いた時も真",
#  "引数": {}, "戻り値": ["やめるなら真"]}
func startle_interrupted() -> bool:
	var other: Variant = partner.get_ref() if partner != null else null
	if conversation_controlled or target != null or light_on or pointer_pressed or not pointer_present:
		return true
	if other != null and other.conversation_controlled:
		return true
	return startle_phase in ["approach", "charge"] and pointer_point.distance_to(startle_origin) > STARTLE_ABORT_DISTANCE


# {"責務": "驚かしをやめて通常の行動へ戻す",
#  "処理": "自分が出した台詞だけを消し、段階を空にする。会話などが行動名を上書き済みなら、行動はそのままにする。乱数は使わない",
#  "引数": {}, "戻り値": []}
func cancel_startle() -> void:
	if startle_phase == "":
		return
	if talk_text in STARTLE_LINES.get(id, STARTLE_DEFAULT_LINES):
		talk_text = ""
	startle_phase = ""
	velocity = Vector2.ZERO
	pending_velocity = Vector2.ZERO
	if action == "startle":
		action = "stop"
		action_timer = 1.0


# {"責務": "ためる長さを返す",
#  "処理": "personalityが低いほど長くためる",
#  "引数": {}, "戻り値": ["秒数"]}
func startle_charge_seconds() -> float:
	return STARTLE_CHARGE_SECONDS / pow(personality, 4)


# {"責務": "驚かしの次の段階へ移る",
#  "処理": "経過を0にする。ためではポインターの方を向き、booとendでは台詞を出す",
#  "引数": {"phase": "次の段階(charge、boo、end)"}, "戻り値": []}
func enter_startle_phase(phase: String) -> void:
	startle_phase = phase
	startle_elapsed = 0.0
	velocity = Vector2.ZERO
	pending_velocity = Vector2.ZERO
	var lines: Array = STARTLE_LINES.get(id, STARTLE_DEFAULT_LINES)
	if phase == "charge":
		face_toward(1 if startle_origin.x >= position.x else -1)
	elif phase == "boo":
		talk_text = lines[0]
	else:
		talk_text = lines[1]


# {"責務": "驚かしの1フレームを進める",
#  "処理": "そっと近づく、ためる、「ばあ！」、終わりのひとこと、の順に進める。せっかちに飛び出す時はためを省く",
#  "引数": {"delta": "経過秒数"}, "戻り値": []}
func step_startle(delta: float) -> void:
	startle_elapsed += delta
	if startle_phase == "approach":
		var distance := startle_goal - position
		if distance.length() > 3 and startle_elapsed < STARTLE_APPROACH_LIMIT:
			set_velocity(distance.normalized() * minf(STARTLE_SPEED * personality, distance.length() / maxf(delta, 0.001)))
			position = clamp_position(position + velocity * delta)
		else:
			enter_startle_phase("boo" if startle_rush else "charge")
	else:
		velocity = Vector2.ZERO
		if startle_phase == "charge" and startle_elapsed >= startle_charge_seconds():
			enter_startle_phase("boo")
		elif startle_phase == "boo" and startle_elapsed >= STARTLE_BOO_SECONDS:
			enter_startle_phase("end")
		elif startle_phase == "end" and startle_elapsed >= STARTLE_END_SECONDS:
			cancel_startle()
	follow_angle(deg_to_rad(clampf(velocity.x * 0.08, -5.5, 5.5)), delta)


# {"責務": "跳ねている度合いを返す",
#  "処理": "boo の始めの短い間だけ、0から1へ上がって0へ戻る",
#  "引数": {}, "戻り値": ["0から1"]}
func startle_pop() -> float:
	if startle_phase != "boo":
		return 0.0
	return sin(PI * minf(startle_elapsed / STARTLE_POP_SECONDS, 1.0))


# {"責務": "驚かしの見た目の拡縮を返す",
#  "処理": "ためでは縦に縮んで横に広がる。booの始めは一瞬大きくなる。それ以外は等倍",
#  "引数": {}, "戻り値": ["横と縦の倍率"]}
func startle_scale() -> Vector2:
	if startle_phase == "charge":
		return Vector2.ONE.lerp(Vector2(1.15, 0.75), minf(startle_elapsed / 0.15, 1.0))
	return Vector2.ONE + Vector2(0.3, 0.35) * startle_pop()


# {"責務": "指定の場所へ向かわせる",
#  "処理": "部屋の範囲に収めた目的地と、移動中の行動名・速さを保存する。水浴びや眺めは次のstepで中断される",
#  "引数": {"point": "目的地", "travel_action": "移動中の行動名", "speed": "速さ"}, "戻り値": []}
func go_to(point: Vector2, travel_action: String = "click_move", speed: float = 75) -> void:
	# Finish the current loop/turn before responding; never cancel half a revolution.
	target = clamp_position(point)
	navigation_action = travel_action
	navigation_speed = speed


# {"責務": "指定の左右へ向けて静止させる",
#  "処理": "向きと停止を設定する。傾きは急に0へ戻さず、以後のstepで0へ追従させる",
#  "引数": ["向き(1で右、-1で左)"], "戻り値": []}
func face_toward(direction: int) -> void:
	set_velocity(Vector2(direction, 0))
	velocity = Vector2.ZERO
	pending_velocity = Vector2.ZERO


# {"責務": "傾きを目標の傾きへなめらかに近づける",
#  "処理": "フレーム時間に依存しない 1-exp(-delta/時定数) の割合で近づけ、目標との差が極小なら目標へ揃える。乱数は使わない",
#  "引数": ["目標の傾き(ラジアン)", "経過秒数"], "戻り値": []}
func follow_angle(goal: float, delta: float) -> void:
	angle = lerpf(angle, goal, 1.0 - exp(-delta / SWAY_TAU))
	if absf(angle - goal) < SWAY_SNAP:
		angle = goal


# {"責務": "1フレーム分の移動・行動・傾きを進める",
#  "処理": "光への反応・宙返り・旋回・水浴びと眺め・会話制御・驚かし・通常移動を処理する。会話の拘束や新しい目的地が入ると水浴び・眺め・驚かしをやめる。通常時の傾きは速度から決めた目標へ追従させる",
#  "引数": {"delta": "経過秒数"}, "戻り値": []}
func step(delta: float) -> void:
	delta = maxf(delta, 0)
	elapsed += delta
	talk_cooldown = maxf(0, talk_cooldown - delta)
	afterglow = maxf(0, afterglow - delta)
	bath_cooldown = maxf(0, bath_cooldown - delta)
	startle_cooldown = maxf(0, startle_cooldown - delta)
	startle_reroll = maxf(0, startle_reroll - delta)
	if pointer_present and not pointer_pressed:
		pointer_still += delta
	update_light_state()
	if is_startling() and startle_interrupted():
		cancel_startle()
	if fleeing:
		if conversation_controlled:
			end_flee() # 会話が始まったら逃走をやめて会話に任せる
		else:
			step_flee(delta)
			return
	if afterglow > 0 and target == null and not conversation_controlled:
		# 余韻中はその場で浮いて待つ。目的地や会話の指示があればそちらを優先する。
		velocity = Vector2.ZERO
		follow_angle(0.0, delta)
		return
	if action == "loop":
		loop_elapsed += delta
		var progress := clampf(loop_elapsed / loop_duration, 0, 1)
		var orbit := TAU * progress
		position = loop_start + Vector2(facing * (loop_travel * progress + loop_radius.x * sin(orbit)), -loop_radius.y * (1 - cos(orbit)))
		# 開始時の傾きは急に消さず、宙返りの回転へ余弦で滑らかに引き継ぐ(回転自体の角速度を大きく乱さない)。
		var carry := 0.5 * (1.0 + cos(PI * minf(loop_elapsed / LOOP_CARRY_SECONDS, 1.0)))
		angle = -facing * orbit + loop_angle_offset * carry # Godot positive rotation is clockwise (pygame is opposite).
		if progress >= 1:
			angle = 0 # 宙返り中の回転は2πに達して見た目は0と同じ。以後は0から追従する。
			action = "forward"
			action_timer = rng.randf_range(2.5, 5.5)
			set_velocity(Vector2(facing, 0) * random_speed())
		return
	if turning:
		turn_elapsed += delta
		var progress := minf(turn_elapsed / 0.6, 1.0)
		turn_scale = maxf(0.08, absf(cos(progress * PI)))
		if progress >= 0.5:
			facing = turn_target
		if progress >= 1:
			turning = false
			turn_scale = 1
			velocity = pending_velocity
		follow_angle(0.0, delta)
		return
	# 会話・イベントの拘束や新しい目的地が入ったら、水浴びも眺めもやめて指示に従う。
	if conversation_controlled or target != null:
		bathing = false
		watching = false
	if bathing:
		step_bath(delta)
		return
	if not watching:
		update_watching()
	if watching:
		step_watching(delta)
		return
	if conversation_controlled and target == null:
		velocity = Vector2.ZERO
		follow_angle(0.0, delta)
		return
	if is_startling():
		step_startle(delta)
		return
	if try_startle():
		return
	if target != null:
		var distance: Vector2 = target - position
		if distance.length() <= 3:
			position = target
			target = null
			if navigation_action == "bath_move" and not conversation_controlled:
				start_bath()
				return
			action = "talk_wait" if conversation_controlled else "stop"
			action_timer = 1.0 if conversation_controlled else rng.randf_range(0.8, 1.8)
			velocity = Vector2.ZERO
		else:
			action = navigation_action
			set_velocity(distance.normalized() * minf(navigation_speed * personality, distance.length() / maxf(delta, 0.001)))
	else:
		action_timer -= delta
		if action_timer <= 0:
			choose_action()
	if turning or action == "loop":
		follow_angle(0.0, delta)
		return
	var next := position + velocity * delta
	var reflected := velocity
	if next.x < bounds.position.x or next.x > bounds.end.x:
		reflected.x *= -1
	if next.y < bounds.position.y or next.y > bounds.end.y:
		reflected.y *= -1
	position = clamp_position(next)
	if reflected != velocity:
		set_velocity(reflected)
	follow_angle(deg_to_rad(clampf(velocity.x * 0.08, -5.5, 5.5)), delta)


# {"責務": "描画する位置を返す",
#  "処理": "浮遊の上下動を足す。水浴び中は始めと終わりの0.5秒で滑らかに沈む分も足す。驚かしでは、ためで下端を保ったまま縮み、booで跳ねる分を足す",
#  "引数": {}, "戻り値": ["描画位置"]}
func draw_position() -> Vector2:
	var dip := 0.0
	if bathing:
		dip = BATH_DIP * clampf(minf(bath_elapsed, bath_seconds() - bath_elapsed) * 2.0, 0.0, 1.0)
	if startle_phase == "charge":
		dip = half_size.y * (1.0 - startle_scale().y)
	dip -= STARTLE_POP_HEIGHT * startle_pop()
	return position + Vector2(0, sin(elapsed * bob_speed * TAU + bob_phase) * bob_height + dip)


# {"責務": "持っている物を置く位置を体の中心からのずれで返す",
#  "処理": "口でくわえる場合は顔の下寄り、手の場合は体の横の短い手の位置にする",
#  "引数": [], "戻り値": ["向きを反映したずれ"]}
func carry_offset() -> Vector2:
	var ratio := Vector2(0.3, 0.4) if carry_style == "mouth" else Vector2(0.85, 0.25)
	return Vector2(facing * half_size.x * ratio.x, half_size.y * ratio.y)


# {"責務": "食べ物1個を食べ終える秒数を返す", "処理": "短い手は口まで届きにくいので、口でくわえる場合より長い",
#  "引数": [], "戻り値": ["秒数"]}
func eat_seconds() -> float:
	return 1.8 if carry_style == "mouth" else 3.4


# {"責務": "食事の進み具合から食べ物の位置と残りを返す",
#  "処理": "口でくわえる場合は口元で3回かじる。短い手は2回口へ運び損ねてから、届いて3回かじる",
#  "引数": ["0から1の進み具合"], "戻り値": ["offset（体の中心からのずれ）とleft（残りの割合）"]}
func eat_pose(progress: float) -> Dictionary:
	var done := clampf(progress, 0.0, 1.0)
	var mouth := Vector2(facing * half_size.x * 0.3, half_size.y * 0.4)
	var offset := mouth
	var eaten := done
	if carry_style != "mouth":
		# 前半は手を持ち上げても口まで6割しか届かず、手元へ戻る。
		var fumble := 0.55
		var reach := 1.0
		if done < fumble:
			reach = 0.6 * absf(sin(PI * 2.0 * done / fumble))
		offset = carry_offset().lerp(mouth, reach)
		eaten = clampf((done - fumble) / (1.0 - fumble), 0.0, 1.0)
	return {"offset": offset, "left": 1.0 - floorf(eaten * 3.0 + 0.0001) / 3.0}


func snapshot() -> Dictionary:
	return {"name": id, "x": position.x, "y": position.y, "vx": velocity.x, "vy": velocity.y, "facing": facing, "action": action, "turning": turning, "spin": angle, "target": [target.x, target.y] if target != null else null, "talk": talk_text}
