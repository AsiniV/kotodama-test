extends SceneTree
## Worker-only observer. Drive H05, E, a real viewport click and Space, then read the live views.
const EVENT := &"module_operation_committed_3d"
var bus: Node
var world: Node
var fx: Node
var player: CharacterBody3D
var last := {}
var replay := false
var report := {"commits": [], "zones": [], "actions": [], "clicks": []}


func _initialize() -> void:
	_run.call_deferred()


func _press(key: Key) -> void:
	for down in [true, false]:
		var event := InputEventKey.new()
		event.keycode = key
		event.physical_keycode = key
		event.pressed = down
		Input.parse_input_event(event)
		Input.flush_buffered_events()


func _click() -> void:
	for down in [true, false]:
		var event := InputEventMouseButton.new()
		event.button_index = MOUSE_BUTTON_LEFT
		event.position = Vector2(582, 378)
		event.pressed = down
		Input.parse_input_event(event)
		Input.flush_buffered_events()


func _walk(point: Vector3) -> void:
	for tick in 100:
		var step := (point - player.position).slide(Vector3.UP)
		if step.length() < 0.06:
			break
		bus.emit_signal(&"module_desired_move_3d", player, &"ai", step.normalized())
		await physics_frame
	await physics_frame
	await physics_frame


func _zone() -> void:
	var listeners := []
	for connection in bus.get_signal_connection_list(EVENT):
		var node: Object = connection.callable.get_object()
		if node != self:
			listeners.append(node.name)
	report.zones.append([player.get_parent().get_meta("zone_id"), listeners, fx.get_instance_id()])


func _door(id: String) -> void:
	var door := current_scene.view_for(id) as Area3D
	await _walk(door.position)
	_press(KEY_E)
	for i in 60:
		await physics_frame
		if not is_instance_valid(door):
			break
	await physics_frame
	_zone()


func _data() -> Dictionary:
	var state: Dictionary = world.serialize()
	return {"inventory": state.entities.player.inventory, "hp": state.entities.target.health,
		"journal": state.applied_operations, "placements": state.placements}


func _commit(receipt: Dictionary) -> void:
	if replay:
		return
	last = receipt
	report.commits.append({"receipt": receipt, "frame": Engine.get_process_frames(), "data": _data()})


func _visible() -> Array:
	var visible := []
	for slot in fx._pool:
		if not slot.id.is_empty():
			visible.append([slot.id, slot.text, slot.meshes.size()])
	return visible


func _observe(action: String, key: Key = KEY_NONE) -> void:
	var row := {"action": action, "before": _data(), "input": Engine.get_process_frames()}
	if key == KEY_NONE:
		_click()
	else:
		_press(key)
	await physics_frame
	await physics_frame
	await RenderingServer.frame_post_draw
	row.frame = Engine.get_process_frames()
	row.visible = _visible()
	row.cursor = fx._next
	row.after = _data()
	await create_timer(0.82).timeout
	if not last.is_empty():
		row.replayed = last.operation_id
		replay = true
		bus.emit_signal(EVENT, last) # A delayed redelivery must not restart either effect.
		replay = false
	row.late = _visible()
	row.playing = current_scene.get_node("ActionSFX").get_children().any(func(v): return v.playing)
	row.late_cursor = fx._next
	report.actions.append(row)


func _run() -> void:
	bus = root.get_node("SignalBus")
	world = root.get_node("WorldState")
	change_scene_to_file(ProjectSettings.get_setting("application/run/main_scene"))
	while current_scene == null:
		await process_frame
	await physics_frame
	await physics_frame
	fx = current_scene.get_node("FeedbackComponent")
	player = current_scene.view_for("player")
	var scenario: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(OS.get_cmdline_user_args()[0]))
	for i in int(scenario.toggles):
		_press(KEY_V)
	report.setting = fx._effects
	bus.connect(EVENT, _commit)
	if scenario.burst:
		await _walk(Vector3(2, 0, 0))
		for i in 10:
			_press(KEY_E)
		report.burst = _visible()
		await create_timer(0.85).timeout
		report.drained = _visible()
	else:
		bus.connect(&"module_build_3d", func(_p, _turn, commit, result):
			if commit:
				report.clicks.append(result.reason))
		_zone()
		_press(KEY_E)
		await _observe("funds")
		_press(KEY_E)
		await _walk(Vector3(2, 0, 0))
		await _observe("sale", KEY_E)
		await _observe("sold out", KEY_E)
		await _walk(Vector3.ZERO)
		_press(KEY_E)
		await _observe("place")
		await _observe("occupied")
		_press(KEY_E)
		for i in 2:
			await _door("portal")
			await _door("arch")
		await _door("portal")
		await _observe("miss", KEY_SPACE)
		await _walk(Vector3(1.5, 0, 0))
		var mesh := current_scene.view_for("target").get_node("Visual") as MeshInstance3D
		var paint := mesh.get_active_material(0)
		await _observe("hit", KEY_SPACE)
		report.restored = mesh.material_override == null and mesh.get_active_material(0) == paint
	await current_scene.get_node("ActionSFX").drain()
	print("H43 ", JSON.stringify(report))
	quit()
