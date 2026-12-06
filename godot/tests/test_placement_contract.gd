extends SceneTree
## Report the real placement validator's results for the shared Python oracle.

const ContentLoader = preload("res://scripts/content_loader.gd")


func _initialize() -> void:
	var arguments := OS.get_cmdline_user_args()
	if arguments.size() != 2:
		push_error("Expected request and result JSON filenames")
		quit(1)
		return
	var parser := JSON.new()
	if parser.parse(FileAccess.get_file_as_string(arguments[0])) != OK or not parser.data is Array:
		push_error("Invalid placement test requests")
		quit(1)
		return
	var results: Array = []
	for request in parser.data:
		var document: Variant = request.document
		var before := JSON.stringify(document)
		var loader := ContentLoader.new()
		# The loader checks the "objects" array of the already-parsed placement document.
		var objects: Variant = document.get("objects") if document is Dictionary else null
		var accepted := loader.validate_placements(objects)
		if JSON.stringify(document) != before:
			push_error("Placement validation modified its input")
			quit(1)
			return
		results.append({"id": request.id, "accepted": accepted, "error": loader.error})
	var report := FileAccess.open(arguments[1], FileAccess.WRITE)
	if report == null:
		push_error("Cannot write placement test report")
		quit(1)
		return
	report.store_string(JSON.stringify(results))
	report.close()
	print("GODOT_PLACEMENT_TESTS cases=", results.size())
	quit(0)
