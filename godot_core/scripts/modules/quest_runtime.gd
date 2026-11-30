extends Node
## Attach once and pass this node as the quests argument to SaveSystem.set_references().

signal module_quest_started(quest_id: String)
signal module_quest_completed(quest_id: String, rewards: Array)
signal module_quest_failed(quest_id: String)
## Intermediate stage rewards are delivered immediately. Final rewards use the completed signal.
signal module_quest_stage_rewarded(quest_id: String, stage_id: String, rewards: Array)

const QUEST_DIR := "res://data/quests"

var quest_flags: Dictionary = {}
var _quests: Dictionary = {}
var _active: Dictionary = {}  # quest ID -> current stage ID
var _completed: Array = []
var _failed: Array = []


func _ready() -> void:
	_load_quests()
	var bus := get_node_or_null("/root/SignalBus")
	if bus == null:
		push_warning("Quest: SignalBus is unavailable")
		return
	for channel in get_signal_list():
		if not String(channel.name).begins_with("module_quest_"):
			continue
		if not bus.has_signal(channel.name):
			bus.add_user_signal(channel.name, channel.args)
		Signal(self, channel.name).connect(Signal(bus, channel.name).emit)
	# The runtime can enter the scene before the first giver registers its channels.
	if not bus.has_signal(&"module_quest_offered"):
		bus.add_user_signal(&"module_quest_offered", [
			{"name": "quest_id", "type": TYPE_STRING}, {"name": "giver_id", "type": TYPE_STRING}
		])
	bus.connect(&"module_quest_offered", start_quest.unbind(1))


func _load_quests() -> void:
	var directory := DirAccess.open(QUEST_DIR)
	if directory == null:
		return
	for filename in directory.get_files():
		if filename.get_extension().to_lower() != "json":
			continue
		var path := QUEST_DIR.path_join(filename)
		var bundle: Variant = JSON.parse_string(FileAccess.get_file_as_string(path))
		if not bundle is Dictionary or not bundle.get("quests") is Array:
			push_warning("Quest: expected a QuestGraphList in %s" % path)
			continue
		for quest in bundle.quests:
			if not quest is Dictionary or not _index_quest(quest):
				push_warning("Quest: skipped an invalid or duplicate quest in %s" % path)


func _index_quest(quest: Dictionary) -> bool:
	var id: Variant = quest.get("quest_id")
	if not id is String or id.is_empty() or _quests.has(id):
		return false
	if not quest.get("dependencies") is Array or not quest.get("items_required") is Array:
		return false
	if not quest.get("stages") is Array or quest.stages.is_empty():
		return false
	var stage_ids := []
	for stage in quest.stages:
		if not stage is Dictionary or not stage.get("id") is String:
			return false
		if stage.id.is_empty() or stage.id in stage_ids:
			return false
		if stage.get("requirements") != null and not stage.requirements is Array:
			return false
		if stage.get("conditions") != null and not stage.conditions is Dictionary:
			return false
		if stage.get("rewards") != null and not stage.rewards is Array:
			return false
		stage_ids.append(stage.id)
	quest["stage_ids"] = stage_ids
	_quests[id] = quest
	return true


func get_stage_id(quest_id: String) -> String:
	return _active.get(quest_id, "")


func start_quest(quest_id: String) -> bool:
	if not _quests.has(quest_id) or _active.has(quest_id) or quest_id in _completed or quest_id in _failed:
		return false
	var quest: Dictionary = _quests[quest_id]
	for dependency in quest.dependencies:
		if dependency not in _completed:
			return false
	_active[quest_id] = quest.stage_ids[0]
	module_quest_started.emit(quest_id)
	return true


## Facts map item IDs to quantities, flags to values, and "location" to the current location ID.
## Supplying the stage ID prevents a repeated completion from advancing the next stage.
func advance_quest(quest_id: String, stage_id: String, facts: Dictionary = {}) -> bool:
	if not _active.has(quest_id) or _active[quest_id] != stage_id:
		return false
	var quest: Dictionary = _quests[quest_id]
	var index: int = quest.stage_ids.find(stage_id)
	var stage: Dictionary = quest.stages[index]
	var context := quest_flags.duplicate()
	context.merge(facts, true)
	if stage.get("location") and stage.location != context.get("location"):
		return false
	if not _has_all(stage.get("requirements"), context) or not _conditions_met(stage.get("conditions"), context):
		return false
	var rewards: Array = stage.rewards.duplicate(true) if stage.get("rewards") else []
	if index + 1 == quest.stages.size():
		if not _has_all(quest.items_required, context):
			return false
		_active.erase(quest_id)
		_completed.append(quest_id)
		module_quest_completed.emit(quest_id, rewards)
	else:
		_active[quest_id] = quest.stage_ids[index + 1]
		if not rewards.is_empty():
			module_quest_stage_rewarded.emit(quest_id, stage_id, rewards)
	return true


func fail_quest(quest_id: String) -> bool:
	if not _active.erase(quest_id):
		return false
	_failed.append(quest_id)
	module_quest_failed.emit(quest_id)
	return true


func _has_all(ids: Variant, facts: Dictionary, count: float = 1.0) -> bool:
	if ids == null:
		return true
	for id in ids:
		var value: Variant = facts.get(id)
		if value is bool:
			value = int(value)
		if not (value is int or value is float) or value < count:
			return false
	return true


func _conditions_met(conditions: Variant, facts: Dictionary) -> bool:
	if conditions == null:
		return true
	for key in conditions:
		var expected: Variant = conditions[key]
		match key:
			"item", "items":
				var ids: Array = expected if expected is Array else [expected]
				var count: Variant = conditions.get("count", 1)
				if not (count is int or count is float) or count < 1 or not _has_all(ids, facts, count):
					return false
			"count":
				if not conditions.has("item") and not conditions.has("items"):
					return false
			"flag":
				if not expected is String or not _has_all([expected], facts):
					return false
			"text_key", "keys":
				continue  # Localization metadata in GameIR.
			_:
				var actual: Variant = facts.get(key)
				if not facts.has(key):
					return false
				if typeof(expected) != typeof(actual):
					if not ((expected is int or expected is float) and (actual is int or actual is float)):
						return false
				if actual != expected:
					return false
	return true


## SaveSystem owns file I/O. Stable IDs allow stage progress to survive reordering.
func serialize() -> Dictionary:
	return {
		"active_quests": _active.duplicate(),
		"completed_quests": _completed.duplicate(),
		"failed_quests": _failed.duplicate(),
		"quest_flags": quest_flags.duplicate(true),
	}


func deserialize(data: Dictionary) -> void:
	_active.clear()
	_completed = _known_ids(data.get("completed_quests"))
	_failed = _known_ids(data.get("failed_quests"))
	for id in _completed:
		_failed.erase(id)
	var flags: Variant = data.get("quest_flags")
	quest_flags = flags.duplicate(true) if flags is Dictionary else {}
	var active: Variant = data.get("active_quests")
	if not (active is Dictionary or active is Array):
		return
	for id in active:
		if not _quests.has(id) or id in _completed or id in _failed:
			continue
		# Older SaveSystem snapshots may contain only a list of active quest IDs.
		var stages: Array = _quests[id].stage_ids
		var stage_id: Variant = active[id] if active is Dictionary else stages[0]
		if stage_id in stages:
			_active[id] = stage_id


func _known_ids(ids: Variant) -> Array:
	var known := []
	if ids is Array:
		for id in ids:
			if _quests.has(id) and id not in known:
				known.append(id)
	return known
