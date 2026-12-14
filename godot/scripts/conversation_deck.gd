extends RefCounted
## Read the shared deck with the normalization of the shared contract (spec/conversation).
## Invalid steps and cards are dropped like the Python game does; this runtime then excludes
## whole cards it cannot play, instead of executing them partially.

const ObjectModel = preload("res://scripts/object_model.gd")
const EventCatalog = preload("res://scripts/event_catalog.gd")

const DEFAULT_SPEAKERS := ["kadoka", "maru"]
const DEFAULT_ACTORS := ["kadoka", "maru", "both"]


# {
#   責務: [
#     parse: 会話デッキを共有契約どおりに正規化し、このランタイムで実行できる会話だけを cards に入れる
#   ]
#   処理: [
#     1: 配列でなければ会話0件にする（エラーにしない）
#     2: 各会話を正規化する（不正な段階を捨て、段階が残らない会話を捨て、weight を1〜999にする）
#     3: 正規化できた会話を normalized に入れる
#     4: 未実装のイベントを含む会話・終端イベントの後に段階が続く会話は、実行せずに skipped として数える
#   ]
#   引数: [
#     raw: conversations.json の内容
#     catalog: イベントID → 目録（空なら、イベントを含む会話は実行できないものとして除外する）
#     speaker_ids: 話者として許可するID（先頭が既定の話者）
#     actor_ids: 行為者として許可するID（先頭が既定の行為者）
#   ]
#   戻り値: [
#     result: cards（実行できる会話）、normalized（契約どおりの正規化結果）、skipped（実行できず除外した数）、error（常に空。寛容読込のため）
#   ]
# }
static func parse(
	raw: Variant,
	catalog: Dictionary = {},
	speaker_ids: Array = DEFAULT_SPEAKERS,
	actor_ids: Array = DEFAULT_ACTORS
) -> Dictionary:
	var result := {"cards": [], "normalized": [], "skipped": 0, "error": ""}
	if not raw is Array:
		return result
	for entry in raw:
		var conversation := _normalize_conversation(entry, catalog, speaker_ids, actor_ids)
		if conversation.is_empty():
			continue
		if conversation.has("unsupported"):
			result.skipped += 1
			continue
		var card := {"weight": conversation.weight, "steps": conversation.steps}
		result.normalized.append(card)
		if _playable(card.steps, catalog):
			result.cards.append(card)
		else:
			result.skipped += 1
	return result


static func _normalize_conversation(entry: Variant, catalog: Dictionary, speaker_ids: Array, actor_ids: Array) -> Dictionary:
	if not entry is Dictionary:
		return {}
	var steps: Array = []
	var raw_steps: Variant = entry.get("steps")
	if raw_steps is Array:
		for raw_step in raw_steps:
			var step := _normalize_step(raw_step, catalog, speaker_ids, actor_ids)
			if step.has("unsupported"):
				return {"unsupported": true}
			if not step.is_empty():
				steps.append(step)
	else:
		# Legacy shape: one line per speaker in the allowed order, then an optional event.
		for speaker in speaker_ids:
			var line: Variant = entry.get(speaker)
			if line is String and not _words(line).is_empty():
				steps.append({"type": "say", "speaker": speaker, "text": _words(line)})
		if entry.has("event"):
			var event_id: Variant = entry.event
			if catalog.is_empty() and event_id is String and not event_id.strip_edges().is_empty():
				return {"unsupported": true}
			if event_id is String and catalog.has(event_id):
				steps.append({"type": "event", "event": event_id})
	if steps.is_empty():
		return {}
	return {"weight": _weight(entry.get("weight", 1)), "steps": steps}


static func _normalize_step(raw: Variant, catalog: Dictionary, speaker_ids: Array, actor_ids: Array) -> Dictionary:
	if not raw is Dictionary:
		return {}
	var kind: Variant = raw.get("type", "say")
	if kind is String and kind == "say":
		var speaker: Variant = raw.get("speaker", speaker_ids[0] if not speaker_ids.is_empty() else "")
		var text: Variant = raw.get("text")
		if speaker is String and speaker in speaker_ids and text is String and not _words(text).is_empty():
			return {"type": "say", "speaker": speaker, "text": _words(text)}
	elif kind is String and kind in ["move", "take", "put", "eat"]:
		var actor: Variant = raw.get("actor", actor_ids[0] if not actor_ids.is_empty() else "")
		var tag: Variant = raw.get("tag")
		if actor is String and actor in actor_ids and tag is String and not tag.strip_edges().is_empty():
			return {"type": kind, "actor": actor, "tag": ObjectModel.normalize_tag(tag)}
	elif kind is String and kind == "event":
		var event_id: Variant = raw.get("event")
		# Without a catalog no event can be enabled; the whole card is excluded, not played partly.
		if catalog.is_empty() and event_id is String and not event_id.strip_edges().is_empty():
			return {"unsupported": true}
		if event_id is String and catalog.has(event_id):
			return {"type": "event", "event": event_id}
	return {}


# {
#   責務: [
#     _playable: このランタイムが最後まで実行できる会話かを判定する
#   ]
#   処理: [
#     1: 実装済みでないイベントを含むなら実行できない
#     2: 終端イベントが最後の段階でなければ実行できない（その後の段階は到達しない）
#   ]
#   引数: [
#     steps: 正規化済みの段階
#     catalog: イベントID → 目録
#   ]
#   戻り値: [
#     playable: 実行できるなら真
#   ]
# }
static func _playable(steps: Array, catalog: Dictionary) -> bool:
	for index in steps.size():
		var step: Dictionary = steps[index]
		if step.type != "event":
			continue
		if step.event not in EventCatalog.IMPLEMENTED:
			return false
		if catalog[step.event].terminal and index != steps.size() - 1:
			return false
	return true


static func _weight(value: Variant) -> float:
	if not (value is float or value is int) or not is_finite(float(value)):
		return 1.0
	return clampf(float(value), 1.0, 999.0)


static func _words(text: String) -> String:
	var whitespace := RegEx.new()
	whitespace.compile("\\s+")
	return whitespace.sub(text.strip_edges(), " ", true)
