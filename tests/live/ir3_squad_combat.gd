extends SceneTree
## Worker only. No injected damage, work, rewards or selection.
const TRIO := ["ada", "ben", "cam"]
var bus: Node
var world: Node
var player: CharacterBody3D
var selected := PackedStringArray()
var trace := {"orders": [], "hits": [], "defeats": [], "requests": 0, "issues": []}
var order := {}


func _initialize() -> void:
	_run.call_deferred()


func _send(event: InputEvent) -> void:
	Input.parse_input_event(event)
	Input.flush_buffered_events()


func _press(key: Key) -> void:
	for down in [true, false]:
		var event := InputEventKey.new()
		event.physical_keycode = key
		event.keycode = key
		event.pressed = down
		_send(event)


func _button(point: Vector3, button: MouseButton, down: bool) -> void:
	var event := InputEventMouseButton.new()
	event.position = root.get_camera_3d().unproject_position(point)
	event.button_index = button
	event.pressed = down
	_send(event)


func _walk(point: Vector3) -> void:
	bus.emit_signal(&"module_navigate_3d", player, point)
	for tick in 160:
		await physics_frame
		if player.global_position.distance_to(point) <= 0.1:
			await physics_frame
			return
	push_error("Player did not reach %s" % point)


func _hit(target: String, actor: String, damage: int, hp: int) -> void:
	var body: Node3D = current_scene.view_for(actor)
	var victim: Node3D = current_scene.view_for(target)
	var decoy: Node3D = current_scene.view_for("decoy")
	var area := body.get_node("Melee") as Area3D
	trace.hits.append({
		"tick": Engine.get_physics_frames(), "target": target, "actor": actor,
		"damage": damage, "hp": hp, "distance": body.position.distance_to(victim.position),
		"overlap": area.overlaps_body(victim), "lock": body.get_node("Navigator").target_id,
		"decoy": body.position.distance_to(decoy.position), "nearby": area.overlaps_body(decoy),
	})
	# A synchronous retry must encounter H15's cooldown.
	bus.emit_signal(&"module_request_melee_3d", actor)


func _changed(event: Dictionary) -> void:
	order = event
	trace.orders.append(event.duplicate(true))


func _sample() -> Dictionary:
	var state: Dictionary = world.serialize()
	var workers := {}
	for id in TRIO:
		var body: CharacterBody3D = current_scene.view_for(id)
		var nav := body.get_node("Navigator")
		var count := 0
		for child in player.get_parent().get_children():
			if child.get_meta("entity_id", "") == id:
				count += 1
		workers[id] = {
			"count": count, "body": body.get_instance_id(), "active": body.can_process(),
			"visible": body.is_visible_in_tree(), "retired": state.entities[id].get("retired", false),
			"hp": state.entities[id].health, "state": nav.State.keys()[nav.state],
			"source": nav.source, "target": nav.target_id, "post": [body.position.x, body.position.z],
			"at_counter": current_scene.view_for("counter").get_node("Interactable").in_reach(body),
		}
	return {
		"tick": Engine.get_physics_frames(), "workers": workers, "selected": Array(selected),
		"cook": state.order.worker_id, "ms": state.order.remaining_ms, "job": state.order.status,
		"items": state.entities.player.inventory, "journal": state.applied_operations,
		"decoy": state.entities.decoy.health, "wolf": state.entities.wolf.health,
		"present": current_scene.view_for("wolf") != null, "requests": trace.requests,
		"hud": current_scene.get_node("HUD/Order").text,
	}


func _capture(frame: int) -> void:
	await RenderingServer.frame_post_draw
	var path := OS.get_cmdline_user_args()[1].path_join("frame-%d.png" % frame)
	if root.get_texture().get_image().save_png(path) != OK:
		push_error("Missing squad capture")


func _load_room() -> void:
	if change_scene_to_file(ProjectSettings.get_setting("application/run/main_scene")) != OK:
		quit(1)
		return
	while current_scene == null:
		await process_frame
	await physics_frame
	await physics_frame
	player = current_scene.view_for("player")


func _run() -> void:
	bus = root.get_node("SignalBus")
	world = root.get_node("WorldState")
	await _load_room()
	trace.scene = current_scene.scene_file_path
	trace.display = DisplayServer.get_name()
	trace.hz = Engine.physics_ticks_per_second
	trace.speed = Engine.time_scale
	trace.case = world.serialize().world_id
	bus.connect(&"module_selection_changed_3d", func(ids): selected = ids)
	bus.connect(&"module_group_order_changed_3d", _changed)
	bus.connect(&"module_request_melee_3d", func(_id): trace.requests += 1)
	bus.connect(&"module_damaged_3d", _hit)
	var record := func(id, actor, op): trace.defeats.append([id, actor, op])
	bus.connect(&"module_defeated_3d", record)
	_press(KEY_E)
	await _walk(Vector3(-5.4, 0, 0))
	await _walk(Vector3.ZERO)
	_press(KEY_E)
	await process_frame
	_button(Vector3(-4, 0, -3.8), MOUSE_BUTTON_LEFT, true)
	_button(Vector3(-2.8, 0, -0.5), MOUSE_BUTTON_LEFT, false)
	trace.start = _sample()
	var wolf: CharacterBody3D = current_scene.view_for("wolf")
	_button(wolf.global_position, MOUSE_BUTTON_RIGHT, true)
	_button(wolf.global_position, MOUSE_BUTTON_RIGHT, false)
	trace.sent = _sample()
	for tick in 340:
		await physics_frame
		var state: Dictionary = world.serialize()
		if order.get("status", "") != "attacking":
			break
		if state.order.remaining_ms != trace.start.ms:
			trace.issues.append(["worked in combat", tick])
		if trace.hits.size() >= 3 and not trace.has("fight"):
			trace.fight = _sample()
			await _capture(1)
			if trace.case == "removed":
				wolf.queue_free()
				trace.removed = Engine.get_physics_frames()
				trace.requests_at_removal = trace.requests
	trace.finish = _sample()
	trace.panel = current_scene.get_node("HUD/GroupOrder").text
	bus.disconnect(&"module_group_order_changed_3d", _changed)
	bus.disconnect(&"module_defeated_3d", record)
	trace.before_retry = world.serialize().entities.player.inventory
	# Reports are notifications. Neither replay nor a fabricated kill pays loot.
	for retry in 2:
		bus.emit_signal(&"module_group_order_changed_3d", order.duplicate(true))
		for event: Array in trace.defeats:
			bus.emit_signal(&"module_defeated_3d", event[0], event[1], event[2])
		if trace.case == "removed":
			bus.emit_signal(&"module_defeated_3d", "wolf", "ada", "defeat:wolf")
	trace.after_retry = world.serialize().entities.player.inventory
	for tick in 120:
		await physics_frame
		var state: Dictionary = world.serialize()
		var nav: Node = current_scene.view_for(state.order.worker_id).get_node("Navigator")
		if nav.source == "work" and nav.state == nav.State.WORK and not trace.has("resumed"):
			trace.resumed = _sample()
	trace.returned = _sample()
	_press(KEY_E)
	for tick in 120:
		await physics_frame
	trace.end = _sample()
	await _capture(2)
	if trace.case != "removed":
		# Recreate the autoload and room against the worker's native user:// save.
		var script: Script = world.get_script()
		unload_current_scene()
		world.free()
		var machine := root.get_node("StateMachine")
		machine.change_state(machine.GameState.MENU)
		world = script.new()
		world.name = "WorldState"
		root.add_child(world)
		await _load_room()
		trace.loaded = _sample()
	print("H23 ", JSON.stringify(trace))
	quit()
