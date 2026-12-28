extends SceneTree
## Worker-only observer. Successful interactions use the normal WASD and E input path.
var world: Node
var player: CharacterBody3D
var report := {"loads": [], "events": [], "targets": [], "interactions": [], "checks": {}, "changes": []}
var ticket: Dictionary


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


func _capture(frame: int) -> void:
	await RenderingServer.frame_post_draw
	var path := OS.get_cmdline_user_args()[1].path_join("frame-%d.png" % frame)
	if root.get_texture().get_image().save_png(path) != OK:
		push_error("Missing HUD capture")


func _sample() -> Dictionary:
	var state: Dictionary = world.serialize()
	var hud := current_scene.get_node("HUD/Order") as Label
	var inventory := current_scene.get_node("HUD/Inventory") as Label
	return {
		"status": state.order.status, "remaining_ms": state.order.remaining_ms,
		"items": state.entities.player.inventory, "operations": state.applied_operations.keys(),
		"zone": state.zone_snapshot.zone_id, "view": player.get_parent().get_meta("zone_id"),
		"hud": hud.text if hud.is_visible_in_tree() else "",
		"inventory": inventory.text if inventory.is_visible_in_tree() else "",
		"tick": Engine.get_physics_frames(),
	}


func _reject(name: String, owner: String, item: String, actor := "player", id := "") -> void:
	var before := var_to_bytes(world.serialize())
	var accepted: bool = world.apply_order(ticket.order_id if id.is_empty() else id, owner, actor, item)
	report.checks[name] = {"accepted": accepted, "unchanged": before == var_to_bytes(world.serialize())}


func _action(owner: String, actor: String, operation: String) -> void:
	var state: Dictionary = world.serialize()
	report.events.append([owner, actor, operation, state.order.status, state.entities.player.inventory,
		state.applied_operations.get(operation)])
	_reject("reentrant_" + owner, owner, ticket.product_id)


func _change(order: Dictionary, paused: bool, feedback: String) -> void:
	if report.changes.is_empty() or report.changes.back()[0] != order.status:
		report.changes.append([order.status, Engine.get_physics_frames()])
	if feedback == "Wrong item":
		report.wrong = [order.status, paused, feedback]


func _leave() -> void:
	await _walk(KEY_S, 22)
	await _walk(KEY_D, 56)
	await _press()


func _return_to_cafe() -> void:
	await _walk(KEY_W, 22)
	await _walk(KEY_A, 56)
	await _press()


func _run() -> void:
	var scenario: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(OS.get_cmdline_user_args()[0]))
	var bus := root.get_node("SignalBus")
	world = root.get_node("WorldState")
	ticket = world.serialize().order
	bus.connect(&"module_order_action_3d", _action)
	bus.connect(&"module_order_3d", _change)
	bus.connect(&"module_level_loaded", func(id): report.loads.append([id, Engine.get_physics_frames()]))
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
	report.hz = Engine.physics_ticks_per_second
	report.speed = Engine.time_scale
	bus.connect(&"module_interacted", func(id): report.interactions.append(id))
	bus.connect(&"module_interact_target_3d", func(owner, actor): report.targets.append([owner, actor]))
	report.ticket = ticket
	_reject("far", "bar", ticket.product_id)
	# The planner places bar, door and guest at (-3,0), (3,0) and (0,-2.5).
	# Overhead camera yaw is 22 degrees.
	await _walk(KEY_W, 16)
	await _walk(KEY_A, 39)
	await _capture(1)
	report.request = _sample()
	_reject("actor", "bar", ticket.product_id, "guest")
	_reject("id", "bar", ticket.product_id, "player", "unrelated")
	await _press()
	report.start = _sample()
	await _press()
	report.second_press = _sample()
	if scenario.short:
		_finish(int(scenario.max_frames))
		return
	await _walk(KEY_D, 39)
	await _walk(KEY_S, 16)
	await _leave()
	report.away = _sample()
	for tick in 180:
		await physics_frame
	report.waited = _sample()
	await _return_to_cafe()
	report.resumed = _sample()
	for tick in 340:
		if world.serialize().order.status == "ready":
			break
		await physics_frame
	report.ready = _sample()
	# Leave again with the finished product, before any handoff.
	await _leave()
	report.packed = _sample()
	await _return_to_cafe()
	report.returned = _sample()
	_reject("far_serve", "guest", ticket.product_id)
	await _walk(KEY_D, 13)
	await _walk(KEY_W, 32)
	_reject("wrong_product", "guest", "cookie")
	report.rejected = _sample()
	await _press()
	report.delivery = _sample()
	await _press()
	report.retry = _sample()
	_finish(int(scenario.max_frames))


func _finish(frame: int) -> void:
	await _capture(frame)
	print("H14 ", JSON.stringify(report))
	quit()
