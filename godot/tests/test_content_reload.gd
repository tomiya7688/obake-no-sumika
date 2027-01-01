extends SceneTree
## 会話の読み直し。--content-root には書き換えてよい写しを指定する。

var checks: int = 0
var failures: Array[String] = []
var path: String


func _initialize() -> void:
	call_deferred("run_tests")


func check(condition: bool, message: String) -> void:
	checks += 1
	if not condition:
		failures.append(message)
		push_error(message)


# {"責務": "会話ファイルの写しを書き換える", "処理": "内容をそのまま上書きする", "引数": {"text": "書く内容"}, "戻り値": []}
func write(text: String) -> void:
	var file := FileAccess.open(path, FileAccess.WRITE)
	file.store_string(text)
	file.close()


# {"責務": "1件だけの会話デッキの文字列を作る", "処理": "かどかの台詞1つのデッキにする", "引数": {"line": "台詞"}, "戻り値": ["JSON文字列"]}
func deck_text(line: String) -> String:
	return JSON.stringify([{"weight": 1, "steps": [{"type": "say", "speaker": "kadoka", "text": line}]}])


# {"責務": "今のデッキの最初の台詞を返す", "処理": "デッキが空なら空文字", "引数": {"game": "本体"}, "戻り値": ["台詞"]}
func first_line(game: Node2D) -> String:
	return "" if game.conversations.deck.is_empty() else str(game.conversations.deck[0].steps[0].get("text", ""))


# {"責務": "2匹と会話を固定の刻みで進める", "処理": "会話が終わるか上限に達するまで進め、台詞を集める", "引数": {"game": "本体"}, "戻り値": ["話した台詞"]}
func finish_conversation(game: Node2D) -> Array:
	var said: Array = []
	for frame in 3000:
		for ghost in game.ghosts:
			ghost.step(1.0 / 60)
		game.conversations.step(1.0 / 60)
		for ghost in game.ghosts:
			if not ghost.talk_text.is_empty() and ghost.talk_text not in said:
				said.append(ghost.talk_text)
		if game.conversations.phase == "idle":
			break
	return said


func run_tests() -> void:
	var game := (load("res://main.tscn") as PackedScene).instantiate()
	get_root().add_child(game)
	game.set_process(false)
	path = str(game.option("content-root")).path_join("conversations.json")
	if "--watch-content" not in OS.get_cmdline_user_args():
		check(game.content_watcher == null and game.notice == null, "Without the flag nothing watches or draws")
		finish()
		return
	var watcher = game.content_watcher
	var conversations = game.conversations
	check(watcher != null and game.notice != null, "The flag starts watching")
	var original_size: int = conversations.deck.size()
	check(watcher.poll().is_empty() and conversations.pending_cards == null and not game.notice.visible, "An unchanged file is not reloaded")

	write(deck_text("あたらしい"))
	check(watcher.poll().is_empty() and conversations.deck.size() == 1 and first_line(game) == "あたらしい", "A saved change is applied")
	check(game.notice.visible and game.notice.message == "会話を読み込み直しました（1件）", "Success is shown with the count")
	game.notice._process(10.0)
	check(not game.notice.visible, "The notice disappears")

	check(conversations.start(game.ghosts[0]), "A conversation starts")
	conversations.completed_count = 3
	var positions := [game.ghosts[0].position, game.ghosts[1].position]
	var facings := [game.ghosts[0].facing, game.ghosts[1].facing]
	var actions := [game.ghosts[0].action, game.ghosts[1].action]
	write(deck_text("つぎの話"))
	watcher.poll()
	check(conversations.phase == "seek" and first_line(game) == "あたらしい" and not game.notice.visible, "A running conversation keeps the old deck")
	check(positions == [game.ghosts[0].position, game.ghosts[1].position] and facings == [game.ghosts[0].facing, game.ghosts[1].facing] and actions == [game.ghosts[0].action, game.ghosts[1].action] and conversations.completed_count == 3, "Reloading does not touch the ghosts or the count")
	var said := finish_conversation(game)
	check(conversations.phase == "idle" and said == ["あたらしい"], "The old conversation is spoken to the end: " + str(said))
	check(first_line(game) == "つぎの話" and conversations.completed_count == 4 and game.notice.visible, "The new deck is applied after it ends")

	conversations.start(game.ghosts[0])
	write(deck_text("中断の後"))
	watcher.poll()
	conversations.cancel()
	check(first_line(game) == "中断の後", "A cancelled conversation also applies the new deck")

	for broken in ["[{\"weight\":", ""]:
		write(broken)
		var warning: String = watcher.poll()
		check(warning.contains("JSONが壊れています") and first_line(game) == "中断の後", "Broken JSON keeps the current deck: " + broken)
		check(watcher.poll().is_empty(), "The same broken content warns once")
	DirAccess.remove_absolute(path)
	check(watcher.poll().contains("ファイルを読めません") and watcher.poll().is_empty() and first_line(game) == "中断の後", "A missing file warns once and keeps the deck")
	write(deck_text("直した"))
	check(watcher.poll().is_empty() and first_line(game) == "直した", "A fixed file is loaded")

	game.ghosts[0].talk_request = true
	write("[]")
	watcher.poll()
	check(conversations.deck.is_empty() and not game.ghosts[0].conversation_available and not game.ghosts[1].conversation_available and not game.ghosts[0].talk_request, "An empty deck turns conversations off")
	write(JSON.stringify([{"steps": [{"type": "take", "actor": "maru", "tag": "no_such_tag"}]}]))
	watcher.poll()
	check(conversations.deck.is_empty() and conversations.unavailable_count == 1, "Cards that cannot run are counted")
	write(deck_text("もどった"))
	watcher.poll()
	check(original_size > 1 and conversations.unavailable_count == 0 and game.ghosts[0].conversation_available and game.ghosts[1].conversation_available, "Conversations turn back on")

	write(deck_text("間隔"))
	watcher.next_msec = 0
	watcher.step()
	check(first_line(game) == "間隔", "step polls when the interval has passed")
	write(deck_text("すぐ"))
	watcher.step()
	check(first_line(game) == "間隔", "step does not poll again within a second")
	finish()


func finish() -> void:
	print("GODOT_CONTENT_RELOAD_TESTS checks=", checks, " failures=", failures.size())
	quit(0 if failures.is_empty() else 1)
