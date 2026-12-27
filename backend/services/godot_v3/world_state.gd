extends Node
## One v3 autoload per game session. Only the room knows about live views.
const VERSION := 1

signal module_restore_position_3d(zone_id: String, entity_id: String, result: Dictionary)
signal module_record_position_3d(zone_id: String, entity_id: String, position: Vector3)
signal module_position_recorded_3d(zone_id: String, entity_id: String)
signal module_interact_target_3d(owner_id: String, actor_id: String)
signal module_check_interaction_3d(owner_id: String, actor_id: String, result: Dictionary)
signal module_token_granted(owner_id: String, actor_id: String, action: String, token_id: String, operation_id: String)
signal module_token_count_3d(count: int)
signal module_commit_zone_3d(source: String, target: String, leaving: Dictionary, entering: Dictionary, result: Dictionary)
signal module_check_flag_3d(flag: String, result: Dictionary)

var _state: Dictionary


func _ready() -> void:
	_state = JSON.parse_string(FileAccess.get_file_as_string("res://data/world_3d.json"))
	_state.version = VERSION
	_state.flags = {}
	_state.inactive_zones = {}
	_state.applied_operations = {}
	_state.entities[_state.player_id].inventory = {}

	var bus := get_node("/root/SignalBus")
	for channel in get_signal_list():
		if String(channel.name).begins_with("module_") and not bus.has_signal(channel.name):
			bus.add_user_signal(channel.name, channel.args)
	bus.connect(&"module_restore_position_3d", _restore_position)
	bus.connect(&"module_commit_zone_3d", _commit_zone)
	bus.connect(&"module_record_position_3d", _record_position)
	bus.connect(&"module_interact_target_3d", _request_token)
	bus.connect(&"module_level_loaded", _publish_count)
	bus.connect(&"module_check_flag_3d", _check_flag)
	# Bootstrap once per session. A room reload must never resume a paused game.
	get_node("/root/StateMachine").start_game()


func _check_flag(flag: String, result: Dictionary) -> void:
	result.value = _state.flags.get(flag, false)


func serialize() -> Dictionary:
	return _state.duplicate(true)


func _restore_position(zone_id: String, entity_id: String, result: Dictionary) -> void:
	var zone: Dictionary = _state.zone_snapshot
	var positions: Dictionary = zone.positions if zone.zone_id == zone_id else _state.inactive_zones.get(zone_id, {})
	if positions.has(entity_id):
		var xyz: Array = positions[entity_id]
		result.position = Vector3(xyz[0], xyz[1], xyz[2])


func _commit_zone(source: String, target: String, leaving: Dictionary, entering: Dictionary, result: Dictionary) -> void:
	# Accept complete local snapshots only. No nodes, stale player copies or callbacks during commit.
	var actor: String = _state.player_id
	if source != _state.zone_snapshot.zone_id or source == target or not entering.has(actor):
		return
	var saved := {source: {}, target: {}}
	for id: String in _state.entities:
		var zone_id: String = target if id == actor else _state.entities[id].zone_id
		if not saved.has(zone_id):
			continue
		var pos = (leaving if zone_id == source else entering).get(id)
		if not pos is Vector3 or not pos.is_finite():
			return
		saved[zone_id][id] = [pos.x, pos.y, pos.z]
	if leaving.size() != saved[source].size() or entering.size() != saved[target].size():
		return
	if entering.size() < 2:  # Every zone change needs at least the actor and a destination entry.
		return
	_state.inactive_zones[source] = saved[source]
	_state.inactive_zones.erase(target)
	_state.zone_snapshot = {"zone_id": target, "positions": saved[target]}
	_state.entities[actor].zone_id = target
	result.ok = true


func _record_position(zone_id: String, entity_id: String, position: Vector3) -> void:
	var zone: Dictionary = _state.zone_snapshot
	if zone.zone_id != zone_id or not zone.positions.has(entity_id) or not position.is_finite():
		return
	var xyz := [position.x, position.y, position.z]
	if zone.positions[entity_id] != xyz:
		zone.positions[entity_id] = xyz
		get_node("/root/SignalBus").emit_signal(&"module_position_recorded_3d", zone_id, entity_id)


func _operation_id(owner_id: String, owner: Dictionary) -> String:
	# H06 IDs are scoped to one owner. WorldId cannot contain the separator.
	var rule: Dictionary = owner.interactable
	var ordinal: int = 1 if rule.one_shot else owner.get("grants", 0) + 1
	return "%s:%s:%s:%d" % [rule.action, owner_id, rule.token_id, ordinal]


func _request_token(owner_id: String, actor_id: String) -> void:
	var owner: Dictionary = _state.entities.get(owner_id, {})
	if owner.has("interactable"):
		apply_grant(_operation_id(owner_id, owner), owner_id, actor_id, owner.interactable.token_id)


func apply_grant(operation_id: String, owner_id: String, actor_id: String, token_id: String) -> bool:
	var zone: Dictionary = _state.zone_snapshot
	var owner: Dictionary = _state.entities.get(owner_id, {})
	var rule: Dictionary = owner.get("interactable", {})
	if actor_id != _state.player_id or _state.applied_operations.has(operation_id):
		return false
	if rule.is_empty() or owner.zone_id != zone.zone_id or rule.action != "grant_token" or rule.token_id != token_id:
		return false
	# Only the current registry can confirm reach. The command cannot supply its own position.
	var bus := get_node("/root/SignalBus")
	var result := {}
	bus.emit_signal(&"module_check_interaction_3d", owner_id, actor_id, result)
	var position: Vector3 = result.get("position", Vector3.INF)
	if not result.get("allowed", false) or not position.is_finite():
		return false
	if _state.flags.has(owner_id) or operation_id != _operation_id(owner_id, owner):
		return false

	# All checks precede these synchronous writes. No callbacks until the full commit.
	var inventory: Dictionary = _state.entities[actor_id].inventory
	inventory[token_id] = inventory.get(token_id, 0) + 1
	if rule.one_shot:
		_state.flags[owner_id] = true
	else:
		owner.grants = owner.get("grants", 0) + 1
	zone.positions[actor_id] = [position.x, position.y, position.z]
	_state.applied_operations[operation_id] = {
		"owner_id": owner_id, "actor_id": actor_id, "action": rule.action, "token_id": token_id,
	}
	bus.emit_signal(&"module_token_granted", owner_id, actor_id, rule.action, token_id, operation_id)
	_publish_count(zone.zone_id)
	return true


func _publish_count(zone_id: String) -> void:
	if zone_id != _state.zone_snapshot.zone_id:
		return
	var total := 0
	for quantity: int in _state.entities[_state.player_id].inventory.values():
		total += quantity
	get_node("/root/SignalBus").emit_signal(&"module_token_count_3d", total)
