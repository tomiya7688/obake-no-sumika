extends SceneTree
## Report the real conversation deck adapter's results for the shared Python oracle.

const ConversationDeck = preload("res://scripts/conversation_deck.gd")


func _initialize() -> void:
	var arguments := OS.get_cmdline_user_args()
	if arguments.size() != 2:
		push_error("Expected request and result JSON filenames")
		quit(1)
		return
	var parser := JSON.new()
	if parser.parse(FileAccess.get_file_as_string(arguments[0])) != OK or not parser.data is Array:
		push_error("Invalid conversation test requests")
		quit(1)
		return
	var results: Array = []
	for request in parser.data:
		var document: Variant = request.document
		var before := JSON.stringify(document)
		var parsed := ConversationDeck.parse(document, request.catalog, request.speaker_ids, request.actor_ids)
		if JSON.stringify(document) != before:
			push_error("Conversation deck parsing modified its input")
			quit(1)
			return
		results.append({
			"id": request.id,
			"error": parsed.error,
			"skipped": parsed.skipped,
			"cards": parsed.cards,
			"normalized": parsed.normalized,
		})
	var report := FileAccess.open(arguments[1], FileAccess.WRITE)
	if report == null:
		push_error("Cannot write conversation test report")
		quit(1)
		return
	report.store_string(JSON.stringify(results))
	report.close()
	print("GODOT_CONVERSATION_TESTS cases=", results.size())
	quit(0)
