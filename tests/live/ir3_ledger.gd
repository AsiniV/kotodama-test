extends SceneTree
## Worker only. Exercise the assembled E binding and probe the WorldState command boundary.
const OP := "exchange:anvil:1"
var world: Node
var player: CharacterBody3D
var report := {"checks": {}, "loads": [], "events": [], "tokens": [], "interactions": []}


func _initialize() -> void:
	_run.call_deferred()


func _key(code: Key, down: bool) -> void:
	var event := InputEventKey.new()
	event.keycode = code
	event.physical_keycode = code
	event.pressed = down
	Input.parse_input_event(event)
	Input.flush_buffered_events()


func _walk(code: Key, ticks: int) -> void:
	_key(code, true)
	for tick in ticks:
		await physics_frame
	_key(code, false)
	await physics_frame


func _press() -> void:
	_key(KEY_E, true)
	_key(KEY_E, false)
	for tick in 16:
		await physics_frame


func _accounts() -> Dictionary:
	var state: Dictionary = world.serialize()
	var balances := {}
	for id in ["player", "anvil"]:
		balances[id] = state.entities[id].get("inventory", {})
		for amount in balances[id].values():
			if not amount is int:
				push_error("Non-integer balance")
	return {"balances": balances, "journal": state.applied_operations}


func _inspect() -> Dictionary:
	var data := _accounts()
	var label := current_scene.get_node("HUD/Inventory") as Label
	data.hud = label.text if label.is_visible_in_tree() else ""
	data.view = player.get_parent().get_meta("zone_id")
	data.zone = world.serialize().zone_snapshot.zone_id
	data.actor = player.get_meta("entity_id")
	return data


func _probe(name: String, quantity: Variant, op := OP, actor := "player", station := "anvil") -> void:
	var before := var_to_bytes(world.serialize())
	var accepted: bool = world.apply_exchange(op, station, actor, quantity)
	report.checks[name] = {"accepted": accepted, "unchanged": before == var_to_bytes(world.serialize())}


func _exchanged(station: String, actor: String, operation: String) -> void:
	report.events.append([station, actor, operation])
	report.at_signal = _accounts()
	_probe("reentrant", 1)


func _capture(frame: int) -> void:
	await RenderingServer.frame_post_draw
	var path := OS.get_cmdline_user_args()[1].path_join("frame-%d.png" % frame)
	if root.get_texture().get_image().save_png(path) != OK:
		push_error("Missing HUD capture")


func _run() -> void:
	var args := OS.get_cmdline_user_args()
	var scenario: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(args[0]))
	var bus := root.get_node("SignalBus")
	world = root.get_node("WorldState")
	bus.connect(&"module_level_loaded", func(id): report.loads.append(id))
	bus.connect(&"module_exchanged_3d", _exchanged)
	bus.connect(&"module_token_count_3d", func(count): report.tokens.append(count))
	if change_scene_to_file(ProjectSettings.get_setting("application/run/main_scene")) != OK:
		quit(1)
		return
	while current_scene == null:
		await process_frame
	await physics_frame
	await physics_frame
	player = current_scene.view_for("player")
	report.scene = current_scene.scene_file_path
	report.display = DisplayServer.get_name()
	bus.connect(&"module_interacted", func(id): report.interactions.append(id))
	report.targets = []
	bus.connect(&"module_interact_target_3d", func(owner, actor): report.targets.append([owner, actor]))
	_probe("far", 1)
	# The overhead camera rotates the input axes by 22 degrees.
	await _walk(KEY_W, 16)
	await _walk(KEY_A, 39)
	await _capture(1)
	report.before = _inspect()
	_probe("wrong_actor", 1, OP, "anvil")
	_probe("wrong_owner", 1, OP, "player", "gate")
	_probe("forged", 1, "exchange:anvil:2")
	_probe("negative", -1)
	_probe("zero", 0)
	_probe("float", 1.0)
	_probe("bool", true)
	# Three batches require six coal and six ore. Only the second ingredient is short.
	_probe("short_ore", 3)
	if scenario.split:
		_probe("overflow", 2)
	var before_press := var_to_bytes(world.serialize())
	await _press()
	report.unchanged_on_press = before_press == var_to_bytes(world.serialize())
	report.after = _inspect()
	_probe("retry", 1)
	await _walk(KEY_D, 39)
	await _walk(KEY_S, 38)
	await _walk(KEY_D, 56)
	await _press()
	report.away = _inspect()
	_probe("absent", 1, "exchange:anvil:2")
	await _walk(KEY_W, 22)
	await _walk(KEY_A, 56)
	await _press()
	await _walk(KEY_W, 16)
	await _walk(KEY_A, 39)
	_probe("after_return", 1)
	report.returned = _inspect()
	await _capture(int(scenario.max_frames))
	print("H13 ", JSON.stringify(report))
	quit()
