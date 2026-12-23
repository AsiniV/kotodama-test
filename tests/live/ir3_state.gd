extends SceneTree
## Worker-only observer. Use the kiosk's real E binding, including after scene reload.
const ACTOR := "player_0"
const OWNER := "desk-7"
const TOKEN := "ferry-ticket"
const OP := "grant_token:desk-7:ferry-ticket:1"

var bus: Node
var world: Node
var events := []
var grants := []
var counts := []
var recorded := []
var report := {}


func _initialize() -> void:
	_run.call_deferred()


func _plain(value: Variant) -> bool:
	match typeof(value):
		TYPE_NIL, TYPE_STRING, TYPE_INT, TYPE_BOOL:
			return true
		TYPE_FLOAT:
			return is_finite(value)
		TYPE_ARRAY:
			for item in value:
				if not _plain(item):
					return false
			return true
		TYPE_DICTIONARY:
			for key in value:
				if not key is String or not _plain(value[key]):
					return false
			return true
		_:
			return false


func _snapshot() -> Dictionary:
	var data: Dictionary = world.serialize()
	if not _plain(data) or JSON.parse_string(JSON.stringify(data)) == null:
		push_error("Non-JSON session state")
	return data


func _observe_grant(owner_id: String, actor_id: String, action: String, token_id: String, op: String) -> void:
	grants.append([owner_id, actor_id, action, token_id, op])
	report.at_signal = _snapshot()
	if grants.size() == 1:
		report.reentrant = _unchanged(op, owner_id, actor_id, token_id)


func _press() -> void:
	for pressed in [true, false]:
		var event := InputEventKey.new()
		event.keycode = KEY_E
		event.physical_keycode = KEY_E
		event.pressed = pressed
		Input.parse_input_event(event)
		Input.flush_buffered_events()
		await physics_frame


func _walk(ticks: int) -> void:
	for tick in ticks:
		bus.emit_signal(&"module_desired_move_3d", current_scene.view_for(ACTOR), &"ai", Vector3.FORWARD)
		await physics_frame
	await physics_frame
	await physics_frame


func _inspect() -> Dictionary:
	var player := current_scene.get_node(current_scene.get("player_path")) as CharacterBody3D
	var id: String = player.get_meta("entity_id")
	return {
		"actor": id, "view": str(player.get_instance_id()), "room": str(current_scene.get_instance_id()),
		"registered": current_scene.view_for(id) == player and current_scene.view_for(OWNER) != null,
		"position": [player.position.x, player.position.y, player.position.z],
		"hud": current_scene.get_node("HUD/Tokens").text, "state": _snapshot(),
	}


func _unchanged(op: String, owner_id: String, actor_id: String, token_id: String) -> bool:
	var before := var_to_bytes(_snapshot())
	var changed: bool = world.apply_grant(op, owner_id, actor_id, token_id)
	return not changed and before == var_to_bytes(_snapshot())


func _load_room(main: String) -> void:
	if change_scene_to_file(main) != OK:
		push_error("Could not load v3 main scene")
		quit(1)
		return
	while current_scene == null:
		await process_frame
	await physics_frame
	await physics_frame


func _run() -> void:
	bus = root.get_node("SignalBus")
	world = root.get_node("WorldState")
	var main: String = ProjectSettings.get_setting("application/run/main_scene")
	bus.connect(&"module_token_granted", _observe_grant)
	bus.connect(&"module_token_count_3d", func(count): counts.append(count))
	bus.connect(&"module_position_recorded_3d", func(zone, id): recorded.append([zone, id]))
	await _load_room(main)
	report.initial = _inspect()
	var scenario: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(OS.get_cmdline_user_args()[0]))
	if scenario.fresh_only:
		print("H07 ", JSON.stringify(report))
		quit()
		return
	bus.connect(&"module_interacted", func(id): events.append(id))
	var player := current_scene.view_for(ACTOR) as CharacterBody3D
	report.rejected_types = [
		not _plain({"nested": [player]}), not _plain({"nested": [player.get_rid()]}),
		not _plain({"nested": [player.queue_free]}),
	]
	report.far = _unchanged(OP, OWNER, ACTOR, TOKEN)
	var before := var_to_bytes(_snapshot())
	bus.emit_signal(&"module_record_position_3d", "other", ACTOR, Vector3.ZERO)
	bus.emit_signal(&"module_record_position_3d", "pier", "unknown", Vector3.ZERO)
	bus.emit_signal(&"module_record_position_3d", "pier", ACTOR, Vector3.INF)
	report.invalid_positions = before == var_to_bytes(_snapshot())
	await _walk(40)
	report.wrong_actor = _unchanged(OP, OWNER, "player", TOKEN)
	report.wrong_token = _unchanged(OP, OWNER, ACTOR, "other")
	report.wrong_operation = _unchanged("grant_token:desk-7:ferry-ticket:2", OWNER, ACTOR, TOKEN)
	await _press()
	report.granted = _inspect()
	report.replay = _unchanged(OP, OWNER, ACTOR, TOKEN)
	var copy := _snapshot()
	copy.entities[ACTOR].inventory.clear()
	copy.zone_snapshot.positions[ACTOR][0] = 100
	report.isolated = var_to_bytes(report.granted.state) == var_to_bytes(_snapshot())

	# Move after the grant. Replace just the body from a pristine scene resource.
	await _walk(2)
	await process_frame
	var zone := player.get_parent()
	player.free()
	report.removed = not is_instance_valid(player) and current_scene.view_for(ACTOR) == null
	report.absent = _unchanged("grant_token:player:other:1", "player", ACTOR, "other")
	var pristine := (load(main) as PackedScene).instantiate()
	var replacement := pristine.get_node(pristine.get("player_path"))
	replacement.get_parent().remove_child(replacement)
	pristine.free()
	zone.add_child(replacement)
	await physics_frame
	await physics_frame
	await _press()
	report.replaced = _inspect()

	# Unload the owner, the new body, the registry and the HUD together.
	await _load_room(main)
	await _press()
	report.reloaded = _inspect()
	report.same_session = world == root.get_node("WorldState") and not is_instance_valid(replacement)
	report.events = events
	report.grants = grants
	report.counts = counts
	report.recorded = recorded
	print("H07 ", JSON.stringify(report))
	quit()
