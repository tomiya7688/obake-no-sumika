extends SceneTree
## 部屋・イベント定義・画像だけの変更の読み直し。--content-root には書き換えてよい写しを指定する。

const MoteField = preload("res://scripts/mote_field.gd")

var checks: int = 0
var failures: Array[String] = []
var game: Node2D
var root_path: String
var originals: Dictionary = {}
var deck_replacements: int = 0


# {"責務": "テストを始める", "処理": "シーンの準備後に run_tests を呼ぶ", "引数": [], "戻り値": []}
func _initialize() -> void:
	call_deferred("run_tests")


# {"責務": "1件の確認を記録する", "処理": "失敗なら内容を覚えて push_error に出す", "引数": {"condition": "成立すべき条件", "message": "確認の内容"}, "戻り値": []}
func check(condition: bool, message: String) -> void:
	checks += 1
	if not condition:
		failures.append(message)
		push_error(message)


# {"責務": "監視しているファイルの写しのパスを返す", "処理": "定義の相対パスを使う", "引数": {"key": "ファイルの種類"}, "戻り値": ["パス"]}
func file_of(key: String) -> String:
	return root_path.path_join(str(game.content_watcher.files[key].raw))


# {"責務": "写しを書き換える", "処理": "文字列はそのまま、それ以外はJSONにして上書きする", "引数": {"key": "ファイルの種類", "value": "内容"}, "戻り値": []}
func write(key: String, value: Variant) -> void:
	var file := FileAccess.open(file_of(key), FileAccess.WRITE)
	file.store_string(value if value is String else JSON.stringify(value))
	file.close()


# {"責務": "起動時の内容の写しを返す", "処理": "深く複製する", "引数": {"key": "ファイルの種類"}, "戻り値": ["解析済みJSON"]}
func fresh(key: String) -> Variant:
	return originals[key].duplicate(true)


# {"責務": "指定の大きさの単色PNGを書く", "処理": "不透明な画像を保存する", "引数": {"relative": "写しの中の相対パス", "width": "幅", "height": "高さ"}, "戻り値": []}
func write_png(relative: String, width: int, height: int) -> void:
	var image := Image.create(width, height, false, Image.FORMAT_RGBA8)
	image.fill(Color(0.2, 0.6, 0.4, 1.0))
	image.save_png(root_path.path_join(relative))


# {"責務": "ファイルをバイト列で上書きする", "処理": "そのまま書く", "引数": {"relative": "写しの中の相対パス", "bytes": "内容"}, "戻り値": []}
func write_bytes(relative: String, bytes: PackedByteArray) -> void:
	var file := FileAccess.open(root_path.path_join(relative), FileAccess.WRITE)
	file.store_buffer(bytes)
	file.close()


# {"責務": "IDで本体の配置物の番号を探す", "処理": "なければ-1", "引数": {"id": "ID"}, "戻り値": ["番号"]}
func object_index(id: String) -> int:
	for index in game.objects.size():
		if game.objects[index].id == id:
			return index
	return -1


# {"責務": "2匹の変えてはいけない状態を集める", "処理": "向き・行動・速度・乱数の状態", "引数": [], "戻り値": ["状態の配列"]}
func ghost_behaviour() -> Array:
	var result: Array = []
	for ghost in game.ghosts:
		result.append([ghost.facing, ghost.action, ghost.velocity, ghost.rng.state])
	return result


# {"責務": "2匹と会話を固定の刻みで進める", "処理": "条件が成立するか上限まで進める", "引数": {"done": "終了の条件"}, "戻り値": []}
func run_until(done: Callable) -> void:
	for frame in 4000:
		if done.call():
			return
		for ghost in game.ghosts:
			ghost.step(1.0 / 60)
		game.conversations.step(1.0 / 60)


# {"責務": "今の会話を終わらせる", "処理": "中断して2匹を通常行動へ戻す", "引数": [], "戻り値": []}
func end_conversation() -> void:
	if game.conversations.phase != "idle":
		game.conversations.cancel()


# {"責務": "読み直しの確認を順に実行する", "処理": "本体を起動して各場面を確かめ、結果を出して終了する", "引数": [], "戻り値": []}
func run_tests() -> void:
	game = (load("res://main.tscn") as PackedScene).instantiate()
	get_root().add_child(game)
	game.set_process(false)
	root_path = str(game.option("content-root"))
	for key in ["room", "events", "conversations", "characters", "placements"]:
		originals[key] = JSON.parse_string(FileAccess.get_file_as_string(file_of(key)))
	game.conversations.deck_replaced.connect(func(_count: int) -> void: deck_replacements += 1)
	check(game.content_watcher.poll().is_empty() and not game.notice.visible, "Unchanged files do nothing")
	test_room()
	test_room_errors()
	test_room_deferred()
	test_events()
	test_event_running()
	test_character_image()
	test_object_image()
	test_broken_image()
	await test_notice()
	print("GODOT_CONTENT_RELOAD_ROOMS_TESTS checks=", checks, " failures=", failures.size())
	quit(0 if failures.is_empty() else 1)


# {"責務": "部屋の各項目の反映を確かめる", "処理": "範囲・水場・会話距離・粒子・減光・背景を変え、行動と乱数が変わらないことも見る", "引数": [], "戻り値": []}
func test_room() -> void:
	var watcher = game.content_watcher
	var kadoka = game.ghosts[0]
	var maru = game.ghosts[1]
	var motes: RefCounted = game.motes
	var vignette: Sprite2D = game.vignette
	var order: int = vignette.get_index()
	var data: Dictionary = fresh("room")
	data.movement_bounds = [300, 200, 300, 200]
	data.zones.water_rest = [310, 300, 200, 90]
	data.conversation_distance = 180
	data.background.gradient.top = [40, 0, 0]
	kadoka.action = "forward"
	kadoka.position = Vector2(80, 90)
	kadoka.target = Vector2(900, 500)
	kadoka.startle_goal = Vector2(900, 90)
	maru.action = "loop"
	maru.position = Vector2(90, 100)
	var before := ghost_behaviour()
	write("room", data)
	check(watcher.poll().is_empty() and game.notice.message == "部屋を読み込み直しました", "A saved room is applied")
	check(kadoka.position == kadoka.clamp_position(kadoka.position) and kadoka.target == kadoka.clamp_position(kadoka.target) and kadoka.startle_goal == kadoka.clamp_position(kadoka.startle_goal) and kadoka.bounds.position.x > 300, "Position and goals move inside the new bounds")
	check(maru.position == Vector2(90, 100), "A loop keeps its position")
	check(before == ghost_behaviour(), "Facing, action, velocity and random state stay")
	check(kadoka.water == Rect2(310, 300, 200, 90) and maru.water == kadoka.water, "The water zone is applied")
	check(game.conversations.distance == 180.0 and game.conversations.events.distance == 180.0, "Both conversation distances change")
	check(kadoka.bath_point == kadoka.clamp_position(Vector2(512, 420)), "The bath point is clamped again")
	check(is_same(motes, game.motes) and is_same(vignette, game.vignette), "Unchanged motes and vignette are kept")
	check(game.room.background.gradient.top == [40, 0, 0], "The background is replaced")
	data.motes.count = 7
	data.background.vignette.max_inset = 16
	write("room", data)
	watcher.poll()
	check(not is_same(motes, game.motes) and is_same(game.mote_view.field, game.motes) and game.motes.particles.size() == 7, "Changed motes are rebuilt")
	check(game.motes.particles == MoteField.new(game.room.motes, 12345).particles, "Rebuilt motes use the startup seed")
	check(not is_same(vignette, game.vignette) and game.vignette.get_index() == order and game.vignette.get_parent() == game, "The vignette is rebuilt in the same place")
	check(before == ghost_behaviour(), "Rebuilding motes does not draw ghost random numbers")
	maru.action = "forward"
	maru.position = maru.clamp_position(maru.position)
	write("room", fresh("room"))
	watcher.poll()
	check(kadoka.water == Rect2(335, 348, 354, 168) and game.motes.particles.size() == 34, "The original room comes back")


# {"責務": "不正な部屋で今の状態が残ることを確かめる", "処理": "警告が1回だけで、直した後の同じ壊し方で再び警告することを見る", "引数": [], "戻り値": []}
func test_room_errors() -> void:
	var watcher = game.content_watcher
	var near: Dictionary = fresh("room")
	near.conversation_distance = 10
	var wide: Dictionary = fresh("room")
	wide.size = {"width": 1920, "height": 1080}
	for case in [[near, "Conversation distance"], [wide, "960x540"], ["{", "JSONが壊れています"], ["[]", "Invalid JSON object"]]:
		for turn in 2:
			write("room", case[0])
			var warning: String = watcher.poll()
			check(warning.begins_with("部屋を読み直せません（") and warning.contains(case[1]) and warning.ends_with("今の部屋のまま続けます") and game.notice.message == warning, "A bad room warns: " + warning)
			check(watcher.poll().is_empty() and game.conversations.distance == 145.0, "The same bad room warns once")
			write("room", fresh("room"))
			check(watcher.poll().is_empty(), "A fixed room is loaded")


# {"責務": "会話中の部屋の保留と終了後の反映を確かめる", "処理": "会話中に2回書き換えて後の内容が使われることを見る", "引数": [], "戻り値": []}
func test_room_deferred() -> void:
	var watcher = game.content_watcher
	check(game.conversations.start(game.ghosts[0]), "A conversation starts")
	var data: Dictionary = fresh("room")
	data.conversation_distance = 200
	write("room", data)
	watcher.poll()
	data.conversation_distance = 210
	write("room", data)
	watcher.poll()
	check(game.conversations.distance == 145.0, "A conversation holds the room")
	end_conversation()
	check(game.conversations.distance == 210.0 and game.notice.message.contains("部屋を読み込み直しました"), "The latest room is applied when it ends")
	write("room", fresh("room"))
	watcher.poll()


# {"責務": "イベント定義の変更で使える会話が変わることを確かめる", "処理": "削除・追加・会話との同時変更・会話が壊れている間の変更を見る", "引数": [], "戻り値": []}
func test_events() -> void:
	var watcher = game.content_watcher
	var conversations = game.conversations
	var say := {"type": "say", "speaker": "kadoka", "text": "a"}
	write("conversations", [{"steps": [say]}, {"steps": [{"type": "event", "event": "water_bath"}]}])
	watcher.poll()
	check(conversations.deck.size() == 2, "Both cards can run")
	var without: Dictionary = fresh("events")
	without.events.remove_at(0)
	write("events", without)
	game.notice._process(10.0)
	deck_replacements = 0
	watcher.poll()
	check(conversations.deck.size() == 1 and not conversations.catalog.has("water_bath") and deck_replacements == 1 and game.notice.message == "イベント定義を読み込み直しました（会話1件）", "Removing an event removes its card: " + game.notice.message)
	write("events", fresh("events"))
	watcher.poll()
	check(conversations.deck.size() == 2 and game.notice.message == "イベント定義を読み込み直しました（会話2件）", "Adding the event brings it back")

	write("events", without)
	write("conversations", [{"steps": [say]}, {"steps": [say]}, {"steps": [{"type": "event", "event": "water_bath"}]}])
	deck_replacements = 0
	watcher.poll()
	check(deck_replacements == 1 and conversations.deck.size() == 2 and game.notice.message == "イベント定義を読み込み直しました。会話を読み込み直しました（2件）", "Both changes replace the deck once: " + game.notice.message)

	write("conversations", "{")
	watcher.poll()
	write("events", fresh("events"))
	game.notice._process(10.0)
	watcher.poll()
	check(conversations.deck.size() == 3 and game.notice.message == "イベント定義を読み込み直しました（会話3件）", "The last good conversations are used")

	for case in [["{", "JSONが壊れています"], [{"schema_version": 1, "events": []}, "Invalid event catalog"]]:
		write("events", case[0])
		var warning: String = watcher.poll()
		check(warning.begins_with("イベント定義を読み直せません（") and warning.contains(case[1]) and warning.ends_with("今のイベント定義のまま続けます") and conversations.deck.size() == 3, "A bad catalog keeps the current one: " + warning)
		check(watcher.poll().is_empty(), "The same bad catalog warns once")
	write("events", fresh("events"))
	write("conversations", fresh("conversations"))
	watcher.poll()


# {"責務": "イベント実行中の目録の変更で落ちないことを確かめる", "処理": "実行中は保留し、終わってから差し替えることを見る", "引数": [], "戻り値": []}
func test_event_running() -> void:
	var watcher = game.content_watcher
	var conversations = game.conversations
	write("conversations", [{"steps": [{"type": "event", "event": "game_device"}]}])
	watcher.poll()
	check(conversations.start(game.ghosts[0]), "An event conversation starts")
	run_until(func() -> bool: return conversations.phase == "event")
	check(conversations.phase == "event", "The event is running")
	var without: Dictionary = fresh("events")
	without.events.remove_at(1)
	write("events", without)
	watcher.poll()
	check(conversations.catalog.has("game_device"), "The running event keeps its catalog")
	var completed: int = conversations.completed_count
	run_until(func() -> bool: return conversations.phase == "idle")
	check(conversations.phase == "idle" and conversations.completed_count == completed + 1, "The event finishes")
	check(not conversations.catalog.has("game_device") and conversations.deck.is_empty(), "The new catalog applies afterwards")
	write("events", fresh("events"))
	write("conversations", fresh("conversations"))
	watcher.poll()


# {"責務": "キャラクター画像だけの変更を確かめる", "処理": "寸法の違う画像で大きさが変わり、行動と乱数が変わらないことを見る", "引数": [], "戻り値": []}
func test_character_image() -> void:
	var watcher = game.content_watcher
	var maru = game.ghosts[1]
	var path: String = maru_image_path()
	var original := FileAccess.get_file_as_bytes(root_path.path_join(path))
	var old_half: Vector2 = maru.half_size
	var before := ghost_behaviour()
	write_png(path, 120, 40)
	game.notice._process(10.0)
	check(watcher.poll().is_empty() and game.notice.message == "キャラクターの画像を読み込み直しました", "A new character image is applied: " + game.notice.message)
	check(maru.half_size != old_half and game.views[1].texture.get_size() == maru.half_size * 2 and before == ghost_behaviour(), "The size follows the new image")
	game.conversations.start(game.ghosts[0])
	var data: Dictionary = fresh("characters")
	data.characters[0].bubble_y_offset = 3
	write("characters", data)
	watcher.poll()
	write_bytes(path, original)
	watcher.poll()
	game.notice._process(10.0)
	end_conversation()
	check(game.notice.message == "キャラクター設定を読み込み直しました" and maru.half_size == old_half, "A held JSON change keeps its message: " + game.notice.message)
	write("characters", fresh("characters"))
	watcher.poll()


# {"責務": "まるの画像の相対パスを返す", "処理": "起動時の定義から探す", "引数": [], "戻り値": ["パス"]}
func maru_image_path() -> String:
	for item in originals.characters.characters:
		if item.id == "maru":
			return item.image
	return ""


# {"責務": "配置物の画像だけの変更を確かめる", "処理": "実行中の状態と絵のノードが保たれ、大きさと倍率が直ることを見る", "引数": [], "戻り値": []}
func test_object_image() -> void:
	var watcher = game.content_watcher
	var index := object_index("builtin_small_rock")
	var model = game.objects[index]
	var view: Sprite2D = game.object_views[index]
	var original := FileAccess.get_file_as_bytes(root_path.path_join("objects/small_rock.png"))
	var old_size: Vector2 = game.object_sizes[index]
	model.position = Vector2(600, 400)
	model.glowing = true
	model.visible = false
	model.holder = game.ghosts[0]
	write_png("objects/small_rock.png", 20, 60)
	game.notice._process(10.0)
	check(watcher.poll().is_empty() and game.notice.message == "配置物の画像を読み込み直しました", "A new object image is applied: " + game.notice.message)
	check(game.objects[index] == model and game.object_views[index] == view and model.holder == game.ghosts[0] and model.glowing and not model.visible, "The model and its state stay")
	check(view.texture.get_size() == Vector2(20, 60) and game.object_base_scales[index].is_equal_approx(Vector2.ONE * model.width / 20) and game.object_sizes[index].is_equal_approx(Vector2(model.width, model.width * 3)) and game.object_sizes[index] != old_size and view.scale.is_equal_approx(game.object_base_scales[index] * model.draw_scale()), "Texture, scale and size are updated")
	model.holder = null
	model.glowing = false
	model.visible = true
	write_bytes("objects/small_rock.png", original)
	watcher.poll()
	check(game.object_sizes[index] == old_size, "The original image comes back")


# {"責務": "壊れた画像の扱いを確かめる", "処理": "変わらない間は読み直さず、直すと反映し、同じ壊し方で再び警告することを見る", "引数": [], "戻り値": []}
func test_broken_image() -> void:
	var watcher = game.content_watcher
	var original := FileAccess.get_file_as_bytes(root_path.path_join("objects/small_rock.png"))
	var view: Sprite2D = game.object_views[object_index("builtin_small_rock")]
	var texture: Texture2D = view.texture
	for turn in 2:
		write_bytes("objects/small_rock.png", "broken".to_utf8_buffer())
		var warning: String = watcher.poll()
		check(warning.contains("Cannot load image: objects/small_rock.png") and view.texture == texture, "A broken image warns each time it breaks: " + warning)
		# load_placements は image_hashes を空にするので、印が残れば復号を試みていない。
		watcher.loader.image_hashes = {"marker": true}
		check(watcher.poll().is_empty() and watcher.poll().is_empty() and watcher.loader.image_hashes.has("marker"), "An unchanged broken image is not decoded again")
		write_bytes("objects/small_rock.png", original)
		game.notice._process(10.0)
		check(watcher.poll().is_empty() and game.notice.message == "配置物の画像を読み込み直しました", "A repaired image is applied: " + game.notice.message)
		texture = view.texture
	DirAccess.remove_absolute(root_path.path_join("objects/small_rock.png"))
	check(watcher.poll().contains("Missing content") and watcher.poll().is_empty(), "A removed image warns once")
	write_bytes("objects/small_rock.png", original)
	check(watcher.poll().is_empty(), "A restored image is loaded")


# {"責務": "長い知らせが画面内で折り返されることを確かめる", "処理": "短い文の大きさは1行のまま、長い文は幅の上限と複数行になることを見て、描画も1回通す", "引数": [], "戻り値": []}
func test_notice() -> void:
	var notice = game.notice
	var font: Font = notice.font
	var line: float = font.get_height(notice.FONT_SIZE)
	notice.show_message("部屋を読み込み直しました")
	check(notice.box_size() == Vector2(font.get_string_size(notice.message, HORIZONTAL_ALIGNMENT_LEFT, -1, notice.FONT_SIZE).x + 12, line + 6), "A short message keeps its size")
	await process_frame
	for text in ["イベント定義を読み込み直しました。".repeat(8), "a".repeat(400)]:
		notice.show_message(text)
		var size: Vector2 = notice.box_size()
		check(size.x <= 936 and notice.position.x + size.x <= 948 and size.y >= line * 1.5 + 6 and notice.position.y + size.y <= 540, "A long message wraps inside the window: " + str(size))
		await process_frame
