extends SceneTree
## Only the isolated worker runs this driver. Issue real E, marquee and ground clicks.
const TRIO := ["ada", "ben", "cam"]
var bus: Node
var camera: Camera3D
var zone: Node3D
var panel: Label
var selected := PackedStringArray()
var trace := {"events": [], "routes": [], "legs": [], "barista_drift": 0.0, "barista_orders": 0}
var order := {}
var cook_start: Vector3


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


func _button(position: Vector2, button: MouseButton, down: bool) -> void:
	var event := InputEventMouseButton.new()
	event.position = position
	event.button_index = button
	event.pressed = down
	_send(event)


func _right(point: Vector2) -> void:
	_button(point, MOUSE_BUTTON_RIGHT, true)
	_button(point, MOUSE_BUTTON_RIGHT, false)


func _screen(x: float, z: float) -> Vector2:
	return camera.unproject_position(zone.to_global(Vector3(x, 0, z)))


func _xyz(point: Vector3) -> Array:
	return [snappedf(point.x, 0.00001), snappedf(point.y, 0.00001), snappedf(point.z, 0.00001)]


func _changed(event: Dictionary) -> void:
	order = event
	event.target = _xyz(zone.to_local(event.target))
	for member: Dictionary in event.members.values():
		if member.has("target"):
			member.target = _xyz(zone.to_local(member.target))
	event.tick = Engine.get_physics_frames()
	trace.events.append(event)


func _route(body: CharacterBody3D, point: Vector3) -> void:
	var id: String = body.get_meta("entity_id")
	if id == "barista":
		trace.barista_orders += 1
	var map := body.get_world_3d().navigation_map
	var error := point.distance_to(NavigationServer3D.map_get_closest_point(map, point))
	trace.routes.append([order.id, id, _xyz(zone.to_local(point)), error, Engine.get_physics_frames()])


func _observe() -> void:
	var cook := current_scene.view_for("barista") as CharacterBody3D
	trace.barista_drift = maxf(trace.barista_drift, cook.position.distance_to(cook_start))
	var positions := {}
	for id in TRIO:
		var actor := current_scene.view_for(id) as CharacterBody3D
		if actor != null:
			positions[id] = _xyz(actor.position)
	trace.legs[-1].positions.append(positions)


func _begin(x: float, z: float) -> void:
	trace.legs.append({"selection": Array(selected), "positions": []})
	_observe()
	_right(_screen(x, z))


func _finish(frame := 0) -> void:
	for tick in 420:
		await physics_frame
		_observe()
		if order.get("status", "") != "moving":
			break
	for tick in 15:
		await physics_frame
		_observe()
	trace.legs[-1].hud = panel.text if panel.is_visible_in_tree() else ""
	if frame:
		await RenderingServer.frame_post_draw
		var file := OS.get_cmdline_user_args()[1].path_join("frame-%d.png" % frame)
		if root.get_texture().get_image().save_png(file) != OK:
			push_error("Missing group capture")


func _run() -> void:
	bus = root.get_node("SignalBus")
	var main: String = ProjectSettings.get_setting("application/run/main_scene")
	if change_scene_to_file(main) != OK:
		quit(1)
		return
	while current_scene == null:
		await process_frame
	await physics_frame
	await physics_frame
	camera = root.get_camera_3d()
	zone = current_scene.view_for("player").get_parent()
	panel = current_scene.get_node("HUD/GroupOrder")
	trace.scene = current_scene.scene_file_path
	trace.display = DisplayServer.get_name()
	trace.hz = Engine.physics_ticks_per_second
	trace.speed = Engine.time_scale
	cook_start = current_scene.view_for("barista").position
	trace.cook = _xyz(cook_start)
	trace.counter = _xyz(current_scene.view_for("counter").position)
	bus.connect(&"module_selection_changed_3d", func(ids): selected = ids)
	bus.connect(&"module_group_order_changed_3d", _changed)
	bus.connect(&"module_navigate_3d", _route)
	_press(KEY_E)
	await process_frame
	_right(_screen(2.8, 2))
	_button(_screen(-6, -1.5), MOUSE_BUTTON_LEFT, true)
	_button(_screen(-5, 2), MOUSE_BUTTON_LEFT, false)
	_right(current_scene.get_node("HUD/Mode").get_global_rect().get_center())
	_press(KEY_ESCAPE)
	_right(_screen(2.8, 2))
	_press(KEY_ESCAPE)
	trace.ignored = trace.events.size()
	_begin(-6.5, -2.3)
	for tick in 8:
		await physics_frame
		_observe()
	_begin(2.8, 2)
	await _finish(1)
	_begin(6.6, 2)
	await _finish()
	_begin(-5, 1.7)
	for tick in 10:
		await physics_frame
		_observe()
	if not trace.routes.is_empty():
		var victim: String = trace.routes[-1][1]
		trace.removed = victim
		current_scene.view_for(victim).queue_free()
	await _finish(2)
	trace.survivors = Array(selected)
	# Replace the order with a click for a different selection. The former
	# leader must physically stop even though it receives no new destination.
	_begin(-3, 2)
	for tick in 8:
		await physics_frame
		_observe()
	if selected.size() == 2:
		var id := selected[0] if selected[1] == trace.routes[-1][1] else selected[1]
		var position := camera.unproject_position(current_scene.view_for(id).global_position)
		_button(position, MOUSE_BUTTON_LEFT, true)
		_button(position, MOUSE_BUTTON_LEFT, false)
		_begin(-6.5, 1.5)
		await _finish()
	print("H22 ", JSON.stringify(trace))
	quit()
