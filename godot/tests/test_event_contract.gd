extends SceneTree
## Report the real event catalog adapter's results for the shared Python oracle.

const EventCatalog = preload("res://scripts/event_catalog.gd")


func _initialize() -> void:
	var arguments := OS.get_cmdline_user_args()
	if arguments.size() != 2:
		push_error("Expected request and result JSON filenames")
		quit(1)
		return
	var parser := JSON.new()
	if parser.parse(FileAccess.get_file_as_string(arguments[0])) != OK or not parser.data is Array:
		push_error("Invalid event test requests")
		quit(1)
		return
	var results: Array = []
	for request in parser.data:
		var document: Variant = request.document
		var before := JSON.stringify(document)
		var parsed := EventCatalog.parse(document)
		if JSON.stringify(document) != before:
			push_error("Event catalog parsing modified its input")
			quit(1)
			return
		# The catalog is keyed by ID; report it in input order with the same fields as the oracle.
		var events: Array = []
		for event_id in parsed.events:
			var event: Dictionary = parsed.events[event_id]
			events.append({
				"id": event.id,
				"label": event.label,
				"terminal": event.terminal,
				"required_tag": event.required_tag,
			})
		results.append({"id": request.id, "error": parsed.error, "events": events})
	var report := FileAccess.open(arguments[1], FileAccess.WRITE)
	if report == null:
		push_error("Cannot write event test report")
		quit(1)
		return
	report.store_string(JSON.stringify(results))
	report.close()
	print("GODOT_EVENT_TESTS cases=", results.size())
	quit(0)
