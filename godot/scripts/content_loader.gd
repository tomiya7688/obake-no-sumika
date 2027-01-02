extends RefCounted
## Read-only adapter for the source checkout's shared JSON/PNG.
## Full Python validation parity and exported/PCK layouts are later milestones.

const ConversationDeck = preload("res://scripts/conversation_deck.gd")
const ObjectModel = preload("res://scripts/object_model.gd")
const EventCatalog = preload("res://scripts/event_catalog.gd")
const VignetteView = preload("res://scripts/vignette_view.gd")
const MoteField = preload("res://scripts/mote_field.gd")
const ProjectManifest = preload("res://scripts/project_manifest.gd")
const CharacterSchema = preload("res://scripts/character_schema.gd")
const RoomGeometry = preload("res://scripts/room_geometry.gd")
const BackgroundPalette = preload("res://scripts/background_palette.gd")
const PolygonGeometry = preload("res://scripts/polygon_geometry.gd")
var root: String
var error: String = ""
var image_error: bool = false # 直前の読込が画像の失敗で止まったか。監視はこの時だけ同じJSONを再試行する


func fail(message: String) -> Dictionary:
	error = message
	return {}


func path_for(raw: Variant) -> String:
	if not raw is String or raw.strip_edges().is_empty():
		error = "Content path must be a non-empty string"
		return ""
	var relative: String = raw.replace("\\", "/")
	if relative.is_absolute_path() or ":" in relative:
		error = "Content paths must be project-relative: " + relative
		return ""
	var current := root
	for part in relative.split("/"):
		if part == ".." or part.is_empty():
			error = "Unsafe content path: " + relative
			return ""
		if part == ".":
			continue
		var directory := DirAccess.open(current)
		if directory == null or directory.is_link(part):
			error = "Missing directory or unsupported linked path: " + relative
			return ""
		current = current.path_join(part)
	if not FileAccess.file_exists(current) and not DirAccess.dir_exists_absolute(current):
		error = "Missing content: " + relative
		return ""
	return current


func read_json_value(raw: Variant) -> Variant:
	var path := path_for(raw)
	if path.is_empty():
		return null
	var file := FileAccess.open(path, FileAccess.READ)
	if file == null:
		error = "Cannot read JSON: " + str(raw)
		return null
	var parser := JSON.new()
	if parser.parse(file.get_as_text()) != OK:
		error = "Invalid JSON: " + str(raw)
		return null
	return parser.data


func read_json(raw: Variant) -> Dictionary:
	var data: Variant = read_json_value(raw)
	if not error.is_empty():
		return {}
	if not data is Dictionary:
		return fail("Invalid JSON object: " + str(raw))
	return data


# {"責務": "プロジェクト内のPNGを読む",
#  "処理": "相対パスを確かめて読み、指定があれば透明な余白を切り落とす。失敗は error に理由を入れ image_error を立てる",
#  "引数": {"raw": "画像の相対パス", "crop": "余白を切るか"}, "戻り値": ["画像。失敗ならnull"]}
func read_image(raw: Variant, crop: bool) -> Image:
	var path := path_for(raw)
	if path.is_empty():
		image_error = true
		return null
	var image := Image.new()
	if image.load(path) != OK:
		error = "Cannot load image: " + str(raw)
		image_error = true
		return null
	if crop:
		var used := image.get_used_rect()
		if not used.has_area():
			error = "Character image has no visible pixels: " + str(raw)
			image_error = true
			return null
		image = image.get_region(used)
	return image


func finite_number(value: Variant) -> bool:
	return (value is float or value is int) and is_finite(float(value))


# The shared placement contract (spec/placement) limits what the editor may save:
# whole-number coordinates inside the room and a width of 4..512.
func whole_number_in(value: Variant, minimum: float, maximum: float) -> bool:
	return finite_number(value) and float(value) == floorf(float(value)) and float(value) >= minimum and float(value) <= maximum


func validate_placements(value: Variant, room_width: float = 960.0, room_height: float = 540.0) -> bool:
	if not value is Array:
		error = "Placements must contain an objects array"
		return false
	var ids: Array = []
	var tags: Array = []
	for definition in value:
		if not definition is Dictionary or not definition.get("id") is String or definition.id.strip_edges().is_empty() or definition.id in ids:
			error = "Object IDs must be non-empty and unique"
			return false
		if not definition.get("name", definition.id) is String or not definition.get("tag", "") is String or not definition.get("visible", true) is bool:
			error = "Invalid object name, tag or visibility"
			return false
		if not whole_number_in(definition.get("width"), 4, 512) or not whole_number_in(definition.get("x"), 0, room_width) or not whole_number_in(definition.get("y"), 0, room_height):
			error = "Invalid object placement: x and y must be whole numbers inside the room, width a whole number from 4 to 512"
			return false
		var tag := ObjectModel.normalize_tag(definition.get("tag", ""))
		if not tag.is_empty() and tag in tags:
			error = "Object tags must be unique"
			return false
		ids.append(definition.id)
		if not tag.is_empty():
			tags.append(tag)
	return true


# {"責務": "キャラクター定義と画像を読んで検証する",
#  "処理": "共有の形式で正規化し、kadoka と maru の2件であることを確かめてから画像を読む。起動時と読み直しで同じ検査順とエラー文を使う",
#  "引数": {"raw": "解析済みのキャラクターJSON", "room_size": "部屋の大きさ"}, "戻り値": ["definition と image の配列。失敗なら空で error に理由"]}
func load_characters(raw: Variant, room_size: Vector2i) -> Array:
	image_error = false
	var character_reader := CharacterSchema.new()
	var definitions := character_reader.parse(raw, room_size)
	if not character_reader.error.is_empty():
		error = character_reader.error
		return []
	if definitions.size() != 2:
		error = "First-stage runtime requires two characters"
		return []
	var ids: Array = []
	for definition in definitions:
		if definition.id not in ["kadoka", "maru"] or definition.id in ids:
			error = "Expected distinct kadoka and maru IDs"
			return []
		ids.append(definition.id)
	var ghost_data: Array = []
	for definition in definitions:
		var image := read_image(definition.get("image"), true)
		if image == null:
			return []
		ghost_data.append({"definition": definition, "image": image})
	return ghost_data


# {"責務": "配置定義と画像を読んで検証する",
#  "処理": "配置の契約で検査してから、物ごとの画像を読む。起動時と読み直しで同じ検査順とエラー文を使う",
#  "引数": {"value": "配置JSONの objects", "room_width": "部屋の幅", "room_height": "部屋の高さ"}, "戻り値": ["definition と image の配列。失敗なら空で error に理由（0件は成功でも空）"]}
func load_placements(value: Variant, room_width: float, room_height: float) -> Array:
	image_error = false
	if not validate_placements(value, room_width, room_height):
		return []
	var object_data: Array = []
	for definition in value:
		var image := read_image(definition.get("image"), false)
		if image == null:
			return []
		object_data.append({"definition": definition, "image": image})
	return object_data


# {"責務": "読み直しの基準にする内容のハッシュを取る",
#  "処理": "相対パスを確かめて中身のSHA-256を求める。読込のエラー文は変えない",
#  "引数": {"raw": "定義にある相対パス"}, "戻り値": ["SHA-256。読めない時は空文字"]}
func content_sha256(raw: Variant) -> String:
	var previous := error
	var path := path_for(raw)
	error = previous
	return "" if path.is_empty() else FileAccess.get_file_as_string(path).sha256_text()


# {"責務": "プロジェクトの共有JSONとPNGを読んで検証する",
#  "処理": "定義・部屋・キャラクター・配置・イベント・会話を順に読み、不正なら error を入れて中断する。会話・キャラクター・配置は読み直し用に相対パスと内容のハッシュも返す",
#  "引数": {"project_root": "engine_project.json のあるフォルダー"}, "戻り値": ["読込結果。失敗なら空"]}
func load_project(project_root: String) -> Dictionary:
	error = ""
	image_error = false
	root = ""
	var project_directory := DirAccess.open(project_root)
	if project_directory == null:
		return fail("Cannot open project root: " + project_root)
	# Preserve relative --content-root inputs while the definition API takes
	# an absolute filename. Directory resolution follows Godot's path rules.
	root = ProjectSettings.globalize_path(project_directory.get_current_dir()).replace("\\", "/").simplify_path()
	if root != "/" and not root.ends_with(":/"):
		root = root.trim_suffix("/")
	var reader := ProjectManifest.new()
	var manifest := reader.load_manifest(root.path_join("engine_project.json"))
	if not reader.error.is_empty():
		return fail(reader.error)
	if manifest.project_type != "standard":
		return fail("This first-stage runtime supports standard schema v1 projects only")
	var content: Dictionary = manifest.content
	# 読み直しの基準。読込より先に取るので、間に書き換わった分は次の監視で読み直される。
	var characters_sha256 := content_sha256(content.get("characters"))
	var placements_sha256 := content_sha256(content.get("placements"))
	var room := read_json(content.get("room"))
	var characters := read_json(content.get("characters"))
	var placements := read_json(content.get("placements"))
	if not error.is_empty():
		return {}
	var room_reader := RoomGeometry.new()
	room = room_reader.parse(room)
	if not room_reader.error.is_empty():
		return fail(room_reader.error)
	var size: Dictionary = room.size
	if size.width != 960 or size.height != 540:
		return fail("First-stage room size must be 960x540")
	if room.conversation_distance < 80 or room.conversation_distance > 300:
		return fail("Conversation distance must be between 80 and 300")
	var mote_error := MoteField.validate(room.get("motes"), int(size.height))
	if not mote_error.is_empty():
		return fail(mote_error)
	var palette_reader := BackgroundPalette.new()
	var background := palette_reader.parse(room.get("background"), int(size.height))
	if not palette_reader.error.is_empty():
		return fail(palette_reader.error)
	room.background = background
	var vignette_error := VignetteView.validate(room.background.get("vignette"), Vector2i(size.width, size.height))
	if not vignette_error.is_empty():
		return fail(vignette_error)
	var polygon_reader := PolygonGeometry.new()
	room.background.polygons = polygon_reader.parse(room.background.polygons)
	if not polygon_reader.error.is_empty():
		return fail(polygon_reader.error)
	var ghost_data := load_characters(characters, Vector2i(size.width, size.height))
	if not error.is_empty():
		return {}
	var object_data := load_placements(placements.get("objects"), float(size.width), float(size.height))
	if not error.is_empty():
		return {}
	var conversations_sha256 := content_sha256(content.get("conversations"))
	var raw_deck: Variant = read_json_value(content.get("conversations"))
	var raw_events := read_json(content.get("events"))
	if not error.is_empty():
		return {}
	var catalog := EventCatalog.parse(raw_events)
	if not catalog.error.is_empty():
		return fail(catalog.error)
	var deck := ConversationDeck.parse(raw_deck, catalog.events)
	if not deck.error.is_empty():
		return fail(deck.error)
	return {"room": room, "characters": ghost_data, "objects": object_data, "conversations": deck.cards, "events": catalog.events, "skipped_conversations": deck.skipped, "conversations_path": content.get("conversations"), "conversations_sha256": conversations_sha256, "characters_path": content.get("characters"), "characters_sha256": characters_sha256, "placements_path": content.get("placements"), "placements_sha256": placements_sha256}
