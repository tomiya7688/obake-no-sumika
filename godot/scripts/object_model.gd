extends RefCounted
## Placement state only. Shared PNGs/JSON remain unchanged by runtime actions.
# {"責務": "配置物の位置・表示・持ち主を保持する",
#  "フィールド": {"id": "配置ID", "name": "表示名", "tag": "会話が指すタグ", "position": "現在位置",
#    "home_position": "配置時の位置", "width": "表示幅", "visible": "表示中か",
#    "glowing": "発光中か", "holder": "持っているおばけ。持たれていなければnull"}}

var id: String
var name: String
var tag: String
var position: Vector2
var home_position: Vector2
var width: float
var visible: bool
var glowing: bool = false
var holder: Variant = null


static func normalize_tag(value: String) -> String:
	var whitespace := RegEx.new()
	whitespace.compile("\\s+")
	return whitespace.sub(value.strip_edges(), "_", true)


func _init(definition: Dictionary) -> void:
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
	holder = null
	position = Vector2(roundf(actor_position.x + facing * 42), roundf(actor_position.y + 18))
	visible = true
	glowing = false


# {"責務": "おばけに物を持たせる", "処理": "表示して持ち主を記録し、手元か口元へ移す",
#  "引数": ["持つおばけ"], "戻り値": []}
func hold(ghost: Variant) -> void:
	holder = ghost
	visible = true
	glowing = false
	follow()


# {"責務": "持ち主の移動と向きに物を合わせる", "処理": "持たれている時だけ論理位置を更新する",
#  "引数": [], "戻り値": []}
func follow() -> void:
	if holder != null:
		position = holder.position + holder.carry_offset()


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
	return holder.draw_position() + holder.carry_offset() if holder != null else position


# {"責務": "物をしまう", "処理": "持ち主を解除して非表示・消灯にする", "引数": [], "戻り値": []}
func put_away() -> void:
	holder = null
	visible = false
	glowing = false


func snapshot() -> Dictionary:
	return {"id": id, "tag": tag, "x": position.x, "y": position.y, "visible": visible, "glowing": glowing, "holder": holder.id if holder != null else null}
