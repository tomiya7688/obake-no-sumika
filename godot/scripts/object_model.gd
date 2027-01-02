extends RefCounted
## Placement state only. Shared PNGs/JSON remain unchanged by runtime actions.
# {"責務": "配置物の位置・表示・持ち主を保持する",
#  "フィールド": {"id": "配置ID", "name": "表示名", "tag": "会話が指すタグ", "position": "現在位置",
#    "home_position": "配置時の位置", "width": "表示幅", "visible": "表示中か",
#    "glowing": "発光中か", "holder": "持っているおばけ。持たれていなければnull",
#    "eat_elapsed": "食べ始めからの秒数。食べていなければ負の値", "definition": "読み込んだ定義"}}

var id: String
var definition: Dictionary # 読み込んだ定義。読み直しで変わっていないかを比べる
var name: String
var tag: String
var position: Vector2
var home_position: Vector2
var width: float
var visible: bool
var glowing: bool = false
var holder: Variant = null
var eat_elapsed: float = -1.0


static func normalize_tag(value: String) -> String:
	var whitespace := RegEx.new()
	whitespace.compile("\\s+")
	return whitespace.sub(value.strip_edges(), "_", true)


# {"責務": "配置定義から1つの物の初期状態を作る", "処理": "定義を覚え、名前・タグ・位置・幅・表示を設定する",
#  "引数": {"source": "配置定義"}, "戻り値": []}
func _init(source: Dictionary) -> void:
	definition = source
	id = definition.id
	name = definition.get("name", id)
	tag = normalize_tag(definition.get("tag", ""))
	position = Vector2(definition.x, definition.y)
	home_position = position
	width = float(definition.width)
	visible = definition.get("visible", true)


func move_destination() -> Vector2:
	return position if visible else home_position


# {"責務": "物を指定位置の前方へ置いて表示する", "処理": "持ち主を解除し、前方42px・下18pxへ置く",
#  "引数": ["基準位置", "向き"], "戻り値": []}
func take_out(actor_position: Vector2, facing: int) -> void:
	eat_elapsed = -1.0
	holder = null
	position = Vector2(roundf(actor_position.x + facing * 42), roundf(actor_position.y + 18))
	visible = true
	glowing = false


# {"責務": "おばけに物を持たせる", "処理": "表示して持ち主を記録し、手元か口元へ移す",
#  "引数": ["持つおばけ"], "戻り値": []}
func hold(ghost: Variant) -> void:
	eat_elapsed = -1.0
	holder = ghost
	visible = true
	glowing = false
	follow()


# {"責務": "持ち主の移動と向きに物を合わせる", "処理": "持たれている時だけ論理位置を更新する",
#  "引数": [], "戻り値": []}
func follow() -> void:
	if holder != null:
		position = holder.position + held_offset()


# {"責務": "おばけに食べ物を持たせて食べ始める", "処理": "持たせてから食事の経過を0にする",
#  "引数": ["食べるおばけ"], "戻り値": []}
func start_eating(ghost: Variant) -> void:
	hold(ghost)
	eat_elapsed = 0.0


# {"責務": "食事を経過時間だけ進める", "処理": "経過を足し、持ち主の体に応じた所要時間に達したか調べる",
#  "引数": ["経過秒"], "戻り値": ["食べ終わったら真"]}
func advance_eating(delta: float) -> bool:
	eat_elapsed += delta
	return eat_elapsed >= holder.eat_seconds()


# {"責務": "残っている食べ物の割合を返す", "処理": "食べていなければ1、食事中は持ち主のかじり方から求める",
#  "引数": [], "戻り値": ["0から1の残り"]}
func food_left() -> float:
	if holder == null or eat_elapsed < 0:
		return 1.0
	return holder.eat_pose(eat_elapsed / holder.eat_seconds()).left


# {"責務": "持ち主の中心からの物のずれを返す", "処理": "食事中は口へ運ぶ動き、それ以外は持つ位置",
#  "引数": [], "戻り値": ["ずれ"]}
func held_offset() -> Vector2:
	if eat_elapsed < 0:
		return holder.carry_offset()
	return holder.eat_pose(eat_elapsed / holder.eat_seconds()).offset


# {"責務": "描画する大きさの倍率を返す", "処理": "かじるほど小さくする。最小は4割",
#  "引数": [], "戻り値": ["倍率"]}
func draw_scale() -> float:
	return 0.4 + 0.6 * food_left()


# {"責務": "おばけが持っている別の物を置かせる", "処理": "指定した物以外で持ち主が一致する物を手放す。手も口も1個まで",
#  "引数": ["配置物の一覧", "持っているおばけ", "対象から外す物"], "戻り値": []}
static func release_others(items: Array, ghost: Variant, keep: Variant) -> void:
	for other in items:
		if other != keep and other.holder == ghost:
			other.release()


# {"責務": "持っている物を手放す", "処理": "持たれている時だけ持ち主の前方へ置く。発光は変えない",
#  "引数": [], "戻り値": []}
func release() -> void:
	if holder != null:
		var lit := glowing
		take_out(holder.position, holder.facing)
		glowing = lit


# {"責務": "描画する位置を返す", "処理": "持たれている時は持ち主の浮遊に合わせる",
#  "引数": [], "戻り値": ["描画位置"]}
func draw_position() -> Vector2:
	return holder.draw_position() + held_offset() if holder != null else position


# {"責務": "物をしまう", "処理": "持ち主を解除して非表示・消灯にする", "引数": [], "戻り値": []}
func put_away() -> void:
	eat_elapsed = -1.0
	holder = null
	visible = false
	glowing = false


func snapshot() -> Dictionary:
	return {"id": id, "tag": tag, "x": position.x, "y": position.y, "visible": visible, "glowing": glowing, "holder": holder.id if holder != null else null}
