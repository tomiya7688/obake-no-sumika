extends SceneTree
## キャラクター設定と配置の読み直し。--content-root には書き換えてよい写しを指定する。

var checks: int = 0
var failures: Array[String] = []
var game: Node2D
var root_path: String
var originals: Dictionary = {}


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


# {"責務": "IDでキャラクター定義を探す", "処理": "なければ空を返す", "引数": {"data": "キャラクターJSON", "id": "ID"}, "戻り値": ["定義"]}
func character(data: Dictionary, id: String) -> Dictionary:
	for item in data.characters:
		if item.id == id:
			return item
	return {}


# {"責務": "IDで配置定義を探す", "処理": "なければ空を返す", "引数": {"data": "配置JSON", "id": "ID"}, "戻り値": ["定義"]}
func placed(data: Dictionary, id: String) -> Dictionary:
	for item in data.objects:
		if item.id == id:
			return item
	return {}


# {"責務": "IDで本体の配置物モデルを探す", "処理": "なければnull", "引数": {"id": "ID"}, "戻り値": ["モデル"]}
func model_of(id: String) -> Variant:
	for item in game.objects:
		if item.id == id:
			return item
	return null


# {"責務": "2匹の変えてはいけない状態を集める", "処理": "位置・向き・行動・乱数の状態", "引数": [], "戻り値": ["状態の配列"]}
func ghost_state() -> Array:
	var result: Array = []
	for ghost in game.ghosts:
		result.append([ghost.position, ghost.facing, ghost.action, ghost.target, ghost.velocity, ghost.rng.state])
	return result


# {"責務": "配置の4つの並びと描画順がそろっているか確かめる", "処理": "world の子は物がファイルの順、その後におばけ", "引数": {"label": "場面"}, "戻り値": []}
func check_order(label: String) -> void:
	var count: int = game.objects.size()
	var aligned: bool = game.object_views.size() == count and game.object_sizes.size() == count and game.object_base_scales.size() == count and game.world.get_child_count() == count + 2
	if aligned:
		for index in count:
			aligned = aligned and game.world.get_child(index) == game.object_views[index]
		for index in 2:
			aligned = aligned and game.world.get_child(count + index) == game.views[index]
	check(aligned, "Object arrays and drawing order stay aligned: " + label)


# {"責務": "本体を指定フレーム進める", "処理": "固定の刻みで _process を呼ぶ", "引数": {"frames": "フレーム数"}, "戻り値": []}
func advance(frames: int) -> void:
	for frame in frames:
		game._process(1.0 / 60)


# {"責務": "読み直しの確認を順に実行する", "処理": "本体を起動して各場面を確かめ、結果を出して終了する", "引数": [], "戻り値": []}
func run_tests() -> void:
	game = (load("res://main.tscn") as PackedScene).instantiate()
	get_root().add_child(game)
	game.set_process(false)
	root_path = str(game.option("content-root"))
	for key in ["characters", "placements"]:
		originals[key] = JSON.parse_string(FileAccess.get_file_as_string(file_of(key)))
	test_unchanged()
	test_characters()
	test_character_errors()
	test_deferred()
	test_placements()
	test_tags()
	test_water()
	test_missing_image()
	advance(400)
	print("GODOT_CONTENT_RELOAD_SCENE_TESTS checks=", checks, " failures=", failures.size())
	quit(0 if failures.is_empty() else 1)


# {"責務": "変化がない時に何もしないことを確かめる", "処理": "poll の後も表示と絵が同じことを見る", "引数": [], "戻り値": []}
func test_unchanged() -> void:
	var views: Array = game.object_views.duplicate()
	check(game.content_watcher.poll().is_empty() and not game.notice.visible and views == game.object_views, "Unchanged files do nothing")


# {"責務": "キャラクター設定の反映を確かめる", "処理": "値・高さ・順番を変え、位置や行動や乱数が変わらないことも見る", "引数": [], "戻り値": []}
func test_characters() -> void:
	var watcher = game.content_watcher
	var kadoka = game.ghosts[0]
	var maru = game.ghosts[1]
	kadoka.elapsed = 12.3
	var bob_y: float = kadoka.draw_position().y
	var old_speed: float = kadoka.bob_speed
	var before := ghost_state()
	var data: Dictionary = fresh("characters")
	var definition := character(data, "kadoka")
	definition.display_name = "あたらしいかどか"
	definition.native_facing = -1
	definition.personality = 1.84
	definition.behavior_weights = {"stop": 9}
	definition.carry_style = "mouth"
	definition.bubble_y_offset = -50
	definition.start_position = [100, 100]
	data.characters.reverse()
	write("characters", data)
	check(watcher.poll().is_empty(), "A saved character change is applied")
	check(kadoka.id == "kadoka" and game.ghosts[0] == kadoka and kadoka.display_name == "あたらしいかどか" and maru.display_name == "まる", "Characters are matched by id")
	check(kadoka.native_facing == -1 and is_equal_approx(kadoka.personality, 1.84) and kadoka.weights.keys() == ["stop"] and kadoka.carry_style == "mouth" and kadoka.bubble_y_offset == -50.0, "Each field is applied")
	check(is_equal_approx(kadoka.bob_speed, old_speed * 1.84 / 0.92) and absf(kadoka.draw_position().y - bob_y) < 0.01, "Bobbing speed changes without a jump")
	check(before == ghost_state(), "Position, action and random state stay")
	check(game.notice.message == "キャラクター設定を読み込み直しました", "Success is shown")

	definition.display_height = 200
	write("characters", data)
	kadoka.position = kadoka.bounds.position
	kadoka.target = kadoka.bounds.position
	var old_half: Vector2 = kadoka.half_size
	var old_bounds: Rect2 = kadoka.bounds
	var old_bath: Vector2 = kadoka.bath_point
	var state: int = kadoka.rng.state
	watcher.poll()
	check(kadoka.half_size.y == 100.0 and kadoka.half_size.x > old_half.x and kadoka.bounds != old_bounds, "Height changes the body size and bounds")
	check(kadoka.position == kadoka.clamp_position(kadoka.position) and kadoka.target == kadoka.clamp_position(kadoka.target) and kadoka.position != old_bounds.position, "Position and target move inside the new bounds")
	check(game.views[0].texture.get_size() == kadoka.half_size * 2 and game.shadows[0].texture.get_width() == int(kadoka.half_size.x * 2 * 0.58) and game.shadows[0].position == kadoka.position + Vector2(0, 119), "Texture and shadow are rebuilt")
	check(kadoka.bath_point == kadoka.clamp_position(Vector2(512, 420)) and kadoka.rng.state == state and old_bath != null, "The bath point follows the body size")

	definition.display_height = 64
	write("characters", data)
	watcher.poll()
	kadoka.target = null
	kadoka.action = "loop"
	kadoka.position = kadoka.bounds.position
	definition.display_height = 200
	write("characters", data)
	var looping: Vector2 = kadoka.position
	watcher.poll()
	check(kadoka.position == looping and kadoka.half_size.y == 100.0, "A loop keeps its position")
	kadoka.action = "stop"
	write("characters", fresh("characters"))
	watcher.poll()
	check(kadoka.half_size.y == 32.0 and kadoka.display_name == "かどか", "The original settings come back")


# {"責務": "不正なキャラクター定義で今の状態が残ることを確かめる", "処理": "警告が1回だけで、同じ回の文がつながることを見る", "引数": [], "戻り値": []}
func test_character_errors() -> void:
	var watcher = game.content_watcher
	var wrong_id: Dictionary = fresh("characters")
	character(wrong_id, "maru").id = "other"
	var three: Dictionary = fresh("characters")
	var extra: Dictionary = character(fresh("characters"), "maru")
	extra.id = "third"
	three.characters.append(extra)
	var out_of_range: Dictionary = fresh("characters")
	character(out_of_range, "maru").display_height = 999
	character(out_of_range, "kadoka").display_name = "反映されない"
	for case in [[wrong_id, "Expected distinct"], [three, "requires two characters"], ["{\"characters\":", "JSONが壊れています"], [out_of_range, "display_height"], ["[]", "Invalid JSON object"]]:
		write("characters", case[0])
		var warning: String = watcher.poll()
		check(warning.begins_with("キャラクター設定を読み直せません（") and warning.contains(case[1]) and warning.ends_with("今の設定のまま続けます") and game.notice.message == warning, "A bad file warns: " + warning)
		check(watcher.poll().is_empty() and game.ghosts[0].display_name == "かどか" and game.ghosts.size() == 2, "The same bad file warns once")
	write("characters", fresh("characters"))
	check(watcher.poll().is_empty(), "A fixed file is loaded")
	write("placements", "{")
	write("characters", "{")
	game.notice._process(10.0)
	var both: String = watcher.poll()
	check(both.contains("キャラクター設定を読み直せません") and both.contains("配置を読み直せません") and game.notice.message == both, "Warnings of one pass are joined")
	var data: Dictionary = fresh("characters")
	character(data, "kadoka").bubble_y_offset = 5
	write("characters", data)
	write("placements", "[")
	watcher.poll()
	check(game.notice.message.contains("キャラクター設定を読み込み直しました") and game.notice.message.contains("配置を読み直せません"), "Success does not erase a warning")
	write("characters", fresh("characters"))
	write("placements", fresh("placements"))
	watcher.poll()


# {"責務": "会話中の保留と、終了後・中断後の反映を確かめる", "処理": "会話中に2回書き換えて後の内容が使われることを見る", "引数": [], "戻り値": []}
func test_deferred() -> void:
	var watcher = game.content_watcher
	var conversations = game.conversations
	check(conversations.start(game.ghosts[0]), "A conversation starts")
	var first: Dictionary = fresh("characters")
	character(first, "kadoka").display_name = "古い保留"
	write("characters", first)
	watcher.poll()
	var second: Dictionary = fresh("characters")
	character(second, "kadoka").display_name = "後の保留"
	write("characters", second)
	var placements: Dictionary = fresh("placements")
	placed(placements, "builtin_small_rock").x = 250
	write("placements", placements)
	watcher.poll()
	check(game.ghosts[0].display_name == "かどか" and model_of("builtin_small_rock").position.x == 195, "A conversation holds the changes")
	game.notice._process(10.0)
	conversations.phase = "afterglow"
	conversations.timer = 0.0
	conversations.step(0.1)
	check(conversations.phase == "idle" and game.ghosts[0].display_name == "後の保留" and model_of("builtin_small_rock").position.x == 250, "The latest change is applied when it ends")
	check(game.notice.message.contains("配置を読み込み直しました（7個）") and game.notice.message.contains("キャラクター設定を読み込み直しました"), "Both successes are shown together")
	conversations.start(game.ghosts[0])
	write("characters", fresh("characters"))
	write("placements", fresh("placements"))
	watcher.poll()
	conversations.cancel()
	check(game.ghosts[0].display_name == "かどか" and model_of("builtin_small_rock").position.x == 195, "A cancelled conversation also applies")
	check_order("after deferred apply")


# {"責務": "配置の追加・削除・移動・非表示と、変わっていない物の状態を確かめる", "処理": "実行中の状態を作ってから読み直す", "引数": [], "戻り値": []}
func test_placements() -> void:
	var watcher = game.content_watcher
	var large = model_of("builtin_large_rock")
	var device = model_of("builtin_game_device")
	var large_view = game.object_views[game.objects.find(large)]
	large.position = Vector2(600, 400)
	large.glowing = true
	device.visible = true
	var data: Dictionary = fresh("placements")
	placed(data, "builtin_small_rock").x = 300
	placed(data, "builtin_gray_item").visible = false
	data.objects.erase(placed(data, "builtin_mikan"))
	var added: Dictionary = placed(data, "builtin_small_rock").duplicate()
	added.id = "added_rock"
	added.tag = "added"
	data.objects.push_front(added)
	var before := ghost_state()
	write("placements", data)
	check(watcher.poll().is_empty() and game.objects.size() == 7, "Placements are reloaded")
	check(model_of("added_rock") != null and model_of("builtin_mikan") == null and model_of("builtin_small_rock").position.x == 300 and not model_of("builtin_gray_item").visible, "Add, delete, move and hide")
	check(model_of("builtin_large_rock") == large and large.position == Vector2(600, 400) and large.glowing and device.visible and game.object_views[game.objects.find(large)] == large_view, "Unchanged objects keep their runtime state")
	check(game.objects[0].id == "added_rock" and before == ghost_state(), "File order is used and ghosts stay")
	check_order("after add and delete")
	data.objects.reverse()
	write("placements", data)
	watcher.poll()
	check(game.objects[-1].id == "added_rock" and model_of("builtin_large_rock") == large, "Reordering keeps the models")
	check_order("after reorder")
	var broken: Dictionary = data.duplicate(true)
	placed(broken, "added_rock").x = 5000
	write("placements", broken)
	var warning: String = watcher.poll()
	check(warning.begins_with("配置を読み直せません（") and warning.ends_with("今の配置のまま続けます") and watcher.poll().is_empty() and model_of("added_rock").position.x == 300, "Out of range keeps the placement")
	write("placements", {"objects": []})
	watcher.poll()
	check(game.objects.is_empty() and game.conversations.objects.is_empty() and game.notice.message == "配置を読み込み直しました（0個）", "Every object can be removed")
	check_order("after removing all")
	write("placements", fresh("placements"))
	watcher.poll()
	check(game.objects.size() == 7, "Objects come back")


# {"責務": "タグの増減で使える会話が変わることを確かめる", "処理": "共有する辞書の参照も保たれることを見る", "引数": [], "戻り値": []}
func test_tags() -> void:
	var watcher = game.content_watcher
	var conversations = game.conversations
	var shared: Dictionary = conversations.objects
	write("conversations", [{"steps": [{"type": "say", "speaker": "kadoka", "text": "a"}]}, {"steps": [{"type": "move", "actor": "maru", "tag": "new_tag"}]}])
	watcher.poll()
	check(conversations.deck.size() == 1 and conversations.unavailable_count == 1, "A card without its tag is left out")
	var data: Dictionary = fresh("placements")
	placed(data, "builtin_small_rock").tag = "new tag"
	write("placements", data)
	game.notice._process(10.0)
	watcher.poll()
	check(conversations.deck.size() == 2 and conversations.unavailable_count == 0 and game.notice.message == "配置を読み込み直しました（7個）", "Adding a tag enables the card without a conversation message")
	check(is_same(shared, conversations.objects) and is_same(shared, conversations.events.objects) and shared.new_tag == model_of("builtin_small_rock"), "The shared tag table stays")
	write("conversations", [{"steps": [{"type": "move", "actor": "maru", "tag": "new_tag"}]}])
	watcher.poll()
	game.ghosts[0].talk_request = true
	write("placements", fresh("placements"))
	watcher.poll()
	check(conversations.deck.is_empty() and not game.ghosts[0].conversation_available and not game.ghosts[0].talk_request, "Removing the tag disables the card")
	write("placements", data)
	watcher.poll()
	check(conversations.deck.size() == 1 and game.ghosts[0].conversation_available, "The card comes back")
	write("placements", fresh("placements"))
	write("conversations", [{"steps": [{"type": "say", "speaker": "kadoka", "text": "a"}]}])
	watcher.poll()


# {"責務": "水場の移動と削除で水浴びの行き先が変わることを確かめる", "処理": "移動中の目的地と乱数の状態も見る", "引数": [], "戻り値": []}
func test_water() -> void:
	var watcher = game.content_watcher
	var ghost = game.ghosts[0]
	check(ghost.bath_point == Vector2(512, 420), "The bath point starts above the water")
	ghost.go_to(ghost.bath_point, "bath_move", 52)
	var state: int = ghost.rng.state
	var data: Dictionary = fresh("placements")
	placed(data, "builtin_spring").x = 400
	write("placements", data)
	watcher.poll()
	check(ghost.bath_point == Vector2(400, 420) and ghost.target == Vector2(400, 420), "A moved water moves the bath point")
	ghost.action = "bath_move"
	placed(data, "builtin_spring").visible = false
	write("placements", data)
	watcher.poll()
	check(ghost.bath_point == null and ghost.target == null and ghost.action == "stop" and ghost.rng.state == state, "Hidden water stops the trip")
	write("placements", fresh("placements"))
	watcher.poll()
	data = fresh("placements")
	data.objects.erase(placed(data, "builtin_spring"))
	write("placements", data)
	watcher.poll()
	check(ghost.bath_point == null and game.ghosts[1].bath_point == null, "Removed water clears the bath point")
	write("placements", fresh("placements"))
	watcher.poll()


# {"責務": "画像が後から置かれた時に反映されることを確かめる", "処理": "再試行の間は警告を繰り返さないことを見る", "引数": [], "戻り値": []}
func test_missing_image() -> void:
	var watcher = game.content_watcher
	var data: Dictionary = fresh("placements")
	placed(data, "builtin_small_rock").image = "objects/later.png"
	write("placements", data)
	var characters: Dictionary = fresh("characters")
	character(characters, "maru").image = "assets/later.png"
	write("characters", characters)
	var views: Array = game.object_views.duplicate()
	var texture: Texture2D = game.views[1].texture
	var warning: String = watcher.poll()
	check(warning.contains("配置を読み直せません（Missing content: objects/later.png）") and warning.contains("キャラクター設定を読み直せません"), "A missing image warns: " + warning)
	check(watcher.poll().is_empty() and watcher.poll().is_empty() and views == game.object_views and texture == game.views[1].texture, "Retries stay quiet and keep the current state")
	DirAccess.copy_absolute(root_path.path_join("objects/mikan.png"), root_path.path_join("objects/later.png"))
	DirAccess.copy_absolute(root_path.path_join("assets/kadoka.png"), root_path.path_join("assets/later.png"))
	game.notice._process(10.0)
	check(watcher.poll().is_empty() and game.views[1].texture != texture and game.object_views[1] != views[1] and game.notice.message.contains("配置を読み込み直しました"), "A later PNG is picked up without editing JSON")
	check_order("after retry")
	watcher.next_msec = 0
	advance(1)
	check(watcher.poll().is_empty(), "Nothing is left to reload")
