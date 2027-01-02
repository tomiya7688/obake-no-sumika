extends Node2D

const ContentLoader = preload("res://scripts/content_loader.gd")
const GhostModel = preload("res://scripts/ghost_model.gd")
const ObjectModel = preload("res://scripts/object_model.gd")
const ConversationController = preload("res://scripts/conversation_controller.gd")
const BubbleView = preload("res://scripts/bubble_view.gd")
const EventView = preload("res://scripts/event_view.gd")
const NameView = preload("res://scripts/name_view.gd")
const ShadowView = preload("res://scripts/shadow_view.gd")
const VignetteView = preload("res://scripts/vignette_view.gd")
const MoteField = preload("res://scripts/mote_field.gd")
const MoteView = preload("res://scripts/mote_view.gd")
const ContentWatcher = preload("res://scripts/content_watcher.gd")
const NoticeView = preload("res://scripts/notice_view.gd")
var motes: RefCounted
var mote_view: Node2D
var vignette: Sprite2D
var room: Dictionary
var ghosts: Array = []
var views: Array[Sprite2D] = []
var shadows: Array[Sprite2D] = []
var shadow_layer := Node2D.new()
var objects: Array = []
var object_views: Array[Sprite2D] = []
var object_sizes: Array = []
var object_base_scales: Array[Vector2] = []
var ghost_images: Array[Image] = [] # 表示中の絵。読み直しで変わったかを比べる
var object_images: Array[Image] = [] # 配置物の表示中の絵。objects と同じ順
var base_seed: int = 0 # 起動時の乱数の種。粒子の作り直しにも使う
var event_view := EventView.new()
var world := Node2D.new()
var frame_count: int = 0
var test_frames: int = 0
var screenshot: String = ""
var evaluation: FileAccess
var content_watcher: ContentWatcher = null # --watch-content の時だけ作る
var notice: NoticeView = null
var conversations: Variant = null
var bubbles: Array = []
var name_view := NameView.new()
var hovered_id: String = ""
var light_active: bool = false # 右ボタンを押している間だけ true
var light_layer := Node2D.new() # 光の円を生き物より上に描く
var pointer_inside_window: bool = true
var pointer_window_position := Vector2.ZERO
var pointer_seen: bool = false # 実際のマウス入力を受け取ったか。起動直後の既定位置は「にんげん」とみなさない
var pointer_pressed: bool = false # 左・右・中のいずれかのボタンを押しているか
var pointer_buttons: int = 0 # 押しているボタンのビット(左・右・中を個別に持つ)


func option(name: String, fallback: String = "") -> String:
	var args := OS.get_cmdline_user_args()
	var key := "--" + name
	for index in args.size():
		if args[index].begins_with(key + "="):
			return args[index].substr(key.length() + 1)
		if args[index] == key and index + 1 < args.size():
			return args[index + 1]
	return fallback


# {
#   責務: [
#     default_content_root: --content-root が無いときに、共有JSON/PNGを探す場所を決める
#   ]
#   処理: [
#     1: 書き出した実行ファイル（テンプレートから作った版）なら、実行ファイルのあるフォルダーを返す
#     2: ソースから起動したなら、godot/ の親（リポジトリのルート）を返す
#   ]
#   引数: []
#   戻り値: [
#     root: 内容を探すフォルダー
#   ]
# }
func default_content_root() -> String:
	# An exported build keeps res:// inside its package, so its data sits next to the executable.
	if OS.has_feature("template"):
		return OS.get_executable_path().get_base_dir()
	return ProjectSettings.globalize_path("res://").trim_suffix("/").get_base_dir()


# {"責務": "内容を読み込んで画面とモデルを組み立てる",
#  "処理": "部屋・配置物・おばけ・会話を順に作り、指定があれば読み直しの監視を始める。読込に失敗したら終了する",
#  "引数": [], "戻り値": []}
func _ready() -> void:
	var loader := ContentLoader.new()
	var data := loader.load_project(option("content-root", default_content_root()))
	if data.is_empty():
		push_error(loader.error)
		get_tree().quit(1)
		return
	room = data.room
	var bounds := room_rect(room.movement_bounds)
	var water := room_rect(room.zones.water_rest)
	# The mask is background-only: water, objects, ghosts and UI draw above it.
	vignette = VignetteView.new(room.background.vignette, Vector2i(room.size.width, room.size.height))
	add_child(vignette)
	world.y_sort_enabled = true
	add_child(world)
	# Floor shadows draw after the z=0 spring, but below z=1 ghosts/rocks.
	add_child(shadow_layer)
	event_view.z_index = 80
	add_child(event_view)
	name_view.z_index = 90 # Below dialogue, above the room and event effects.
	add_child(name_view)
	get_window().mouse_entered.connect(set_pointer_inside.bind(true))
	get_window().mouse_exited.connect(set_pointer_inside.bind(false))
	pointer_window_position = get_viewport().get_final_transform() * get_viewport().get_mouse_position()
	for item in data.objects:
		var model := ObjectModel.new(item.definition)
		append_object(model, create_object_view(item, model), item.image)
	base_seed = int(option("seed", str(Time.get_ticks_usec() ^ int(Time.get_unix_time_from_system()))))
	motes = MoteField.new(room.motes, base_seed)
	mote_view = MoteView.new(motes)
	# Above the floor/water, below z=1 rocks/ghosts and all dialogue/UI.
	add_child(mote_view)
	light_layer.z_index = 70 # 生き物の上、会話や名前の表示の下
	light_layer.draw.connect(draw_light)
	add_child(light_layer)
	for item in data.characters:
		var image := character_image(item)
		ghost_images.append(image)
		var size := Vector2(image.get_width(), image.get_height())
		var model := GhostModel.new(item.definition, size, bounds, water, base_seed)
		var sprite := Sprite2D.new()
		sprite.texture = ImageTexture.create_from_image(image)
		sprite.z_index = 1
		world.add_child(sprite)
		ghosts.append(model)
		views.append(sprite)
		var shadow := ShadowView.new(size)
		shadow_layer.add_child(shadow)
		shadows.append(shadow)
		var bubble := BubbleView.new()
		bubble.z_index = 100
		add_child(bubble)
		bubbles.append(bubble)
	conversations = ConversationController.new(ghosts, data.conversations, float(room.conversation_distance), objects, data.events)
	print("CONVERSATION_DECK runnable=", conversations.deck.size(), " skipped=", data.skipped_conversations, " missing_tags=", conversations.unavailable_count)
	test_frames = int(option("test-frames", "0"))
	screenshot = option("screenshot")
	var log_path := option("evaluation-log")
	if not log_path.is_empty():
		evaluation = FileAccess.open(log_path, FileAccess.WRITE)
		if evaluation == null:
			push_error("Cannot open evaluation log: " + log_path)
			get_tree().quit(1)
	start_watching(loader, data, log_path)
	refresh_views()
	queue_redraw()


# {"責務": "部屋の定義の [x, y, 幅, 高さ] を矩形にする", "処理": "4要素をそのまま使う", "引数": {"raw": "配列"}, "戻り値": ["矩形"]}
func room_rect(raw: Array) -> Rect2:
	return Rect2(raw[0], raw[1], raw[2], raw[3])


# {"責務": "2枚の絵が同じかを返す", "処理": "大きさ・形式・画素を比べる", "引数": {"a": "絵", "b": "絵"}, "戻り値": ["同じなら真"]}
func same_image(a: Image, b: Image) -> bool:
	return a.get_size() == b.get_size() and a.get_format() == b.get_format() and a.get_data() == b.get_data()


# {"責務": "読み直した部屋を画面と2匹と会話へ反映する",
#  "処理": "移動範囲・水場を2匹へ渡し、会話距離と水浴びの行き先を更新する。粒子は motes が変わった時だけ起動時の種で作り直し、減光マスクは vignette が変わった時だけ同じ描画順で作り直す。背景は描き直す。おばけの乱数は使わない",
#  "引数": {"next_room": "load_room の結果"}, "戻り値": []}
func apply_room(next_room: Dictionary) -> void:
	var previous := room
	room = next_room
	var bounds := room_rect(room.movement_bounds)
	var water := room_rect(room.zones.water_rest)
	for ghost in ghosts:
		ghost.set_room(bounds, water)
	conversations.distance = float(room.conversation_distance)
	conversations.events.distance = float(room.conversation_distance)
	conversations.update_bath_points()
	if room.motes != previous.motes:
		motes = MoteField.new(room.motes, base_seed)
		mote_view.field = motes
	if room.background.vignette != previous.background.vignette:
		var next_vignette := VignetteView.new(room.background.vignette, Vector2i(room.size.width, room.size.height))
		add_child(next_vignette)
		move_child(next_vignette, vignette.get_index())
		remove_child(vignette)
		vignette.queue_free()
		vignette = next_vignette
	queue_redraw()
	refresh_views()


# {"責務": "キャラクターの絵を定義の高さにそろえる",
#  "処理": "縦横比を保って display_height へ縮小・拡大する",
#  "引数": {"item": "definition と image"}, "戻り値": ["表示する絵"]}
func character_image(item: Dictionary) -> Image:
	var image: Image = item.image
	var height := int(item.definition.display_height)
	image.resize(maxi(1, roundi(float(image.get_width()) * height / image.get_height())), height, Image.INTERPOLATE_LANCZOS)
	return image


# {"責務": "配置物1つの絵を world に追加する",
#  "処理": "定義の幅に拡大縮小し、水場は床の面、他は手前の層に置く",
#  "引数": {"item": "definition と image", "model": "配置物モデル"}, "戻り値": ["追加した絵"]}
func create_object_view(item: Dictionary, model: ObjectModel) -> Sprite2D:
	var sprite := Sprite2D.new()
	sprite.texture = ImageTexture.create_from_image(item.image)
	sprite.scale = Vector2.ONE * float(item.definition.width) / item.image.get_width()
	# The spring is a floor surface, not a wall that occludes bathing faces.
	sprite.z_index = 0 if model.tag == "water" else 1
	world.add_child(sprite)
	return sprite


# {"責務": "配置物のモデルと絵を同じ順で一覧に足す",
#  "処理": "モデル・絵・元の倍率・表示の大きさ・読んだ画像の5つの並びをそろえて追加する",
#  "引数": {"model": "配置物モデル", "sprite": "絵", "image": "絵の元の画像"}, "戻り値": []}
func append_object(model: ObjectModel, sprite: Sprite2D, image: Image) -> void:
	object_images.append(image)
	var base: Vector2 = Vector2.ONE * model.width / sprite.texture.get_width()
	objects.append(model)
	object_views.append(sprite)
	object_base_scales.append(base)
	object_sizes.append(sprite.texture.get_size() * base)


# {"責務": "読み直した配置を画面と会話へ反映する",
#  "処理": "IDで対応付け、定義が同じ物はモデルと絵をそのまま使い（画像だけ変わった時はモデルを保ってテクスチャ・倍率・大きさを直す）、変わった物と増えた物は作り直し、消えた物は外す。描画順は起動時と同じ（物がファイルの順、その後におばけ）にする",
#  "引数": {"items": "definition と image の配列"}, "戻り値": []}
func apply_placements(items: Array) -> void:
	var previous := {}
	for index in objects.size():
		previous[objects[index].id] = [objects[index], object_views[index], object_images[index]]
	objects.clear()
	object_views.clear()
	object_images.clear()
	object_base_scales.clear()
	object_sizes.clear()
	for item in items:
		var old: Variant = previous.get(item.definition.id)
		if old != null and old[0].definition == item.definition:
			previous.erase(item.definition.id)
			if not same_image(old[2], item.image):
				old[1].texture = ImageTexture.create_from_image(item.image)
			append_object(old[0], old[1], item.image)
		else:
			var model := ObjectModel.new(item.definition)
			append_object(model, create_object_view(item, model), item.image)
	for old in previous.values():
		world.remove_child(old[1])
		old[1].queue_free()
	for index in object_views.size():
		world.move_child(object_views[index], index)
	conversations.update_placements(objects)
	refresh_views()


# {"責務": "読み直したキャラクター定義を2匹へ反映する",
#  "処理": "IDで対応付けて値を反映する。高さか画像で絵が変わった時は、テクスチャ・大きさ・移動範囲・影と水浴びの行き先を作り直す",
#  "引数": {"items": "definition と image の配列"}, "戻り値": []}
func apply_characters(items: Array) -> void:
	var resized := false
	for item in items:
		for index in ghosts.size():
			var model = ghosts[index]
			if model.id != item.definition.id:
				continue
			model.apply_definition(item.definition)
			var image := character_image(item)
			if same_image(image, ghost_images[index]):
				continue
			ghost_images[index] = image
			views[index].texture = ImageTexture.create_from_image(image)
			model.resize(Vector2(image.get_size()))
			shadows[index].resize(Vector2(image.get_size()))
			resized = true
	if resized:
		conversations.update_bath_points()
	refresh_views()


# {"責務": "内容ファイルの監視と、画面の小さな表示を始める",
#  "処理": "起動引数に --watch-content があり、フレーム数指定・評価ログのない実行だけで監視する。それ以外では何も作らない",
#  "引数": {"loader": "起動時の読込に使ったローダー", "data": "load_project の結果", "log_path": "評価ログの出力先"}, "戻り値": []}
func start_watching(loader: ContentLoader, data: Dictionary, log_path: String) -> void:
	if "--watch-content" not in OS.get_cmdline_user_args() or test_frames > 0 or not log_path.is_empty():
		return
	notice = NoticeView.new()
	add_child(notice)
	content_watcher = ContentWatcher.new(loader, data, conversations, apply_characters, apply_placements, apply_room)
	content_watcher.announced.connect(notice.show_message)


# {"責務": "モデルの状態を画面へ反映する",
#  "処理": "環境粒子・発光・配置物・おばけ・影・吹き出し・名前表示を更新する",
#  "引数": [], "戻り値": []}
func refresh_views() -> void:
	mote_view.queue_redraw()
	event_view.set_objects(objects, object_sizes)
	for index in objects.size():
		object_views[index].position = objects[index].draw_position()
		# かじった食べ物は小さく描く。
		object_views[index].scale = object_base_scales[index] * objects[index].draw_scale()
		object_views[index].visible = objects[index].visible
	for index in ghosts.size():
		var model = ghosts[index]
		shadows[index].follow(model.position, model.half_size.y)
		shadows[index].visible = views[index].visible
		views[index].position = model.draw_position()
		views[index].rotation = model.angle
		views[index].flip_h = model.facing != model.native_facing
		views[index].scale = Vector2(model.turn_scale, 1) * model.startle_scale()
		var bubble = bubbles[index]
		bubble.set_message(model.talk_text)
		var point: Vector2 = model.draw_position() + Vector2(-bubble.extent.x * 0.5, -model.half_size.y - bubble.extent.y - 10 + model.bubble_y_offset)
		bubble.position = Vector2(clampf(point.x, 12, 948 - bubble.extent.x), clampf(point.y, 12, 528 - bubble.extent.y))
	update_hover(pointer_world_position(), pointer_inside_window)
	light_layer.queue_redraw()


# {"責務": "右ボタンのライトの円を描く",
#  "処理": "ライトが出ている時だけ、ポインターの位置に GhostModel.LIGHT_RADIUS の半径で薄い黄白の円を描く",
#  "引数": [], "戻り値": []}
func draw_light() -> void:
	if light_active:
		light_layer.draw_circle(pointer_world_position(), GhostModel.LIGHT_RADIUS, Color(1.0, 0.97, 0.78, 0.28))


# {"責務": "マウス入力からポインターの状態を覚える",
#  "処理": "位置と、実際の入力を受けたこと、左・右・中の押下を個別に保存し、1つでも押していれば押下中とする。右ボタンはライトの状態にも反映する。ホイールは押下に数えない",
#  "引数": {"event": "入力イベント"}, "戻り値": []}
func _input(event: InputEvent) -> void:
	if event is InputEventMouse:
		# Keep window pixels so resizing/fullscreen can remap a stationary pointer.
		# Unlike polling the OS pointer, this also supports viewport-forwarded input.
		pointer_window_position = get_viewport().get_final_transform() * event.position
		pointer_inside_window = true
		pointer_seen = true
	if event is InputEventMouseButton and event.button_index in [MOUSE_BUTTON_LEFT, MOUSE_BUTTON_RIGHT, MOUSE_BUTTON_MIDDLE]:
		var bit: int = 1 << event.button_index
		pointer_buttons = pointer_buttons | bit if event.pressed else pointer_buttons & ~bit
		pointer_pressed = pointer_buttons != 0
	if event is InputEventMouseButton and event.button_index == MOUSE_BUTTON_RIGHT:
		# 右ボタンは光だけに使う。左クリックの send_click() は変えない。
		light_active = event.pressed and pointer_inside_window


func pointer_world_position() -> Vector2:
	return get_global_transform_with_canvas().affine_inverse() * (get_viewport().get_final_transform().affine_inverse() * pointer_window_position)


# {"責務": "ポインターがウィンドウに出入りしたことを反映する",
#  "処理": "外へ出たらライトと押下を消し、次のマウス入力まで「にんげん」を居ないものにする。名前の表示も更新する",
#  "引数": {"inside": "ウィンドウ内にあるか"}, "戻り値": []}
func set_pointer_inside(inside: bool) -> void:
	pointer_inside_window = inside
	if not inside:
		light_active = false # 窓の外では離したボタンを受け取れないことがあるため、ライトを消す
		pointer_buttons = 0
		pointer_pressed = false
		pointer_seen = false
	if inside:
		pointer_window_position = get_viewport().get_final_transform() * get_viewport().get_mouse_position()
	update_hover(pointer_world_position(), inside)


func rendered_bounds(sprite: Sprite2D) -> Rect2:
	var local := sprite.get_rect()
	var result := Rect2(sprite.to_global(local.position), Vector2.ZERO)
	for corner in [local.end, Vector2(local.end.x, local.position.y), Vector2(local.position.x, local.end.y)]:
		result = result.expand(sprite.to_global(corner))
	return result


func update_hover(point: Vector2, inside: bool = true) -> void:
	var selected := -1
	var front_y := -INF
	if inside:
		for index in views.size():
			var sprite := views[index]
			# Undo the same rotation and turn squeeze used for rendering. Viewport
			# stretching/letterboxing is already removed by pointer_world_position.
			if sprite.is_visible_in_tree() and sprite.get_rect().has_point(sprite.to_local(point)) and sprite.global_position.y >= front_y:
				selected = index
				front_y = sprite.global_position.y
	hovered_id = ghosts[selected].id if selected >= 0 else ""
	name_view.set_label(ghosts[selected].display_name if selected >= 0 else "")
	if selected >= 0:
		name_view.place_below(rendered_bounds(views[selected]), Rect2(6, 6, 948, 528))


# {"責務": "おばけが「にんげん」を見つけられるかを返す",
#  "処理": "実際のマウス入力があり、ウィンドウと部屋の中にある時だけ真。フレーム数指定の自動実行では常に偽で、評価の結果を変えない",
#  "引数": {"point": "部屋の座標のポインター"}, "戻り値": ["居れば真"]}
func pointer_present(point: Vector2) -> bool:
	return test_frames == 0 and pointer_seen and pointer_inside_window and Rect2(0, 0, 960, 540).has_point(point)


# {"責務": "1フレーム分の進行",
#  "処理": "監視中なら内容ファイルの変化を確かめ、粒子・おばけ・会話を進めて画面へ反映し、評価ログと自動終了を処理する",
#  "引数": {"delta": "経過秒数"}, "戻り値": []}
func _process(delta: float) -> void:
	if ghosts.is_empty():
		return
	if content_watcher != null:
		content_watcher.step()
	var fixed_delta := 1.0 / 60.0 if test_frames > 0 else minf(delta, 0.05)
	motes.step(fixed_delta)
	var light_point := pointer_world_position()
	for model in ghosts:
		model.set_light(light_active, light_point)
		model.set_pointer(pointer_present(light_point), light_point, pointer_pressed)
		model.step(fixed_delta)
	conversations.step(fixed_delta)
	refresh_views()
	frame_count += 1
	if evaluation != null and frame_count % 10 == 0:
		var snapshots: Array = []
		for model in ghosts:
			snapshots.append(model.snapshot())
		var object_snapshots: Array = []
		for item in objects:
			object_snapshots.append(item.snapshot())
		evaluation.store_line(JSON.stringify({"frame": frame_count, "ghosts": snapshots, "objects": object_snapshots, "conversation": conversations.snapshot()}))
	if test_frames > 0 and frame_count >= test_frames:
		set_process(false)
		if not screenshot.is_empty() and DisplayServer.get_name() != "headless":
			await RenderingServer.frame_post_draw
			var result := get_viewport().get_texture().get_image().save_png(screenshot)
			if result != OK:
				push_error("Screenshot failed")
				get_tree().quit(1)
				return
		print("GODOT_SMOKE_OK frames=", frame_count, " ghosts=", ghosts.size())
		get_tree().quit()


func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventKey and event.pressed and not event.echo:
		if event.keycode == KEY_ESCAPE:
			get_tree().quit()
		if event.keycode == KEY_F11 or (event.keycode == KEY_ENTER and event.alt_pressed):
			var full := DisplayServer.window_get_mode() == DisplayServer.WINDOW_MODE_FULLSCREEN
			DisplayServer.window_set_mode(DisplayServer.WINDOW_MODE_WINDOWED if full else DisplayServer.WINDOW_MODE_FULLSCREEN)
	if event is InputEventMouseButton and event.button_index == MOUSE_BUTTON_LEFT and event.pressed:
		send_click(pointer_world_position())


func send_click(point: Vector2) -> void:
	if ghosts.size() != 2:
		return
	if conversations.phase != "idle":
		conversations.cancel()
	var left = ghosts[0] if ghosts[0].position.x < ghosts[1].position.x else ghosts[1]
	var right = ghosts[1] if left == ghosts[0] else ghosts[0]
	# Clamp the pair's center, not each destination independently, to keep spacing at walls.
	var center := Vector2(
		clampf(point.x, left.bounds.position.x + 60, right.bounds.end.x - 60),
		clampf(point.y, maxf(left.bounds.position.y, right.bounds.position.y), minf(left.bounds.end.y, right.bounds.end.y))
	)
	left.go_to(center + Vector2(-60, 0))
	right.go_to(center + Vector2(60, 0))


func color_from(raw: Array) -> Color:
	return Color(float(raw[0]) / 255, float(raw[1]) / 255, float(raw[2]) / 255)


func _draw() -> void:
	if room.is_empty():
		return
	var background: Dictionary = room.background
	var gradient: Dictionary = background.gradient
	for y in range(0, 540, int(gradient.step)):
		var color := color_from(gradient.top).lerp(color_from(gradient.bottom), float(y) / 540)
		draw_rect(Rect2(0, y, 960, gradient.step), color)
	for layer in background.polygons:
		var points := PackedVector2Array()
		for point in layer.points:
			points.append(Vector2(point[0], point[1]))
		draw_colored_polygon(points, color_from(layer.color))
