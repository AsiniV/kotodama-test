extends SceneTree
## Worker only. Exercise the real viewport, H08 bindings and the installed scene.
var bus: Node
var player: CharacterBody3D
var camera: Camera3D
var hud: Label
var selection: Control
var selected := PackedStringArray()
var trace := {"windows": [], "changes": [], "modes": [], "actions": [], "orders": 0}


func _initialize() -> void:
	_run.call_deferred()


func _send(event: InputEvent) -> void:
	Input.parse_input_event(event)
	Input.flush_buffered_events()


func _key(code: Key, down: bool) -> void:
	var event := InputEventKey.new()
	event.keycode = code
	event.physical_keycode = code
	event.pressed = down
	_send(event)


func _press(code: Key) -> void:
	_key(code, true)
	_key(code, false)


func _button(point: Vector2, down: bool, button := MOUSE_BUTTON_LEFT) -> void:
	var event := InputEventMouseButton.new()
	event.position = point
	event.button_index = button
	event.pressed = down
	_send(event)


func _click(point: Vector2, button := MOUSE_BUTTON_LEFT) -> void:
	_button(point, true, button)
	_button(point, false, button)


func _drag(a: Vector2, b: Vector2, release := true) -> void:
	_button(a, true)
	var event := InputEventMouseMotion.new()
	event.position = b
	event.relative = b - a
	event.button_mask = MOUSE_BUTTON_MASK_LEFT
	_send(event)
	if release:
		_button(b, false)


func _bindings() -> Dictionary:
	var result := {}
	for action in InputMap.get_actions():
		var events := []
		for event in InputMap.action_get_events(action):
			events.append([event.get_instance_id(), event.as_text()])
		result[action] = [InputMap.action_get_deadzone(action), events]
	return result


func _xy(v: Vector2) -> Array:
	return [v.x, v.y]


func _screen(id: String) -> Vector2:
	return camera.unproject_position(current_scene.view_for(id).get_node("Visual").global_position)


func _changed(ids: PackedStringArray) -> void:
	selected = ids.duplicate()
	trace.changes.append(Array(selected))


func _sample(size: Vector2i, frame: int) -> void:
	root.size = size
	for tick in 30:
		await process_frame
		if root.get_visible_rect().size == Vector2(size) and DisplayServer.window_get_size() == size:
			break
	await RenderingServer.frame_post_draw
	var row := {
		"window": _xy(DisplayServer.window_get_size()), "viewport": _xy(root.get_visible_rect().size),
		"top": camera.global_basis.z.is_equal_approx(Vector3.UP), "projection": camera.projection,
		"start_size": camera.size, "hud": hud.text, "visible": selection.is_visible_in_tree()
	}
	trace.windows.append(row)
	var start := camera.global_position
	_key(KEY_D, true)
	for tick in 4:
		await physics_frame
	_key(KEY_D, false)
	row.pan = camera.global_position.x - start.x
	var middle := Vector2(size) * 0.5
	_click(middle, MOUSE_BUTTON_WHEEL_UP)
	row.zoom_in = camera.size
	_click(middle, MOUSE_BUTTON_WHEEL_DOWN)
	row.zoom_out = camera.size
	_click(middle, MOUSE_BUTTON_WHEEL_UP)
	await process_frame

	# Two valid allied bodies whose XZ projection lies inside the same marquee.
	# One is behind the camera. The other is directly under a real HUD label.
	var rear := current_scene.view_for("rear") as CharacterBody3D
	rear.global_position.y = camera.global_position.y + 3
	var watch := current_scene.view_for("watch") as CharacterBody3D
	var panel := hud.get_global_rect()
	var covered := panel.get_center()
	var origin := camera.project_ray_origin(covered)
	watch.global_position = Vector3(origin.x, 0, origin.z)
	await process_frame
	var a := Vector2(12, 12)
	var b := Vector2(size) - a
	var box := Rect2(a, b - a)
	row.behind = camera.is_position_behind(rear.global_position)
	row.covered = panel.has_point(_screen("watch")) and covered.distance_to(_screen("watch")) < 1
	row.inside = []
	for id in ["archer", "foe", "guard", "player", "rear", "scout", "visitor", "watch"]:
		if box.has_point(_screen(id)):
			row.inside.append(id)
	row.archer = _xy(_screen("archer"))
	row.panel = _xy(covered)
	_click(_screen("archer"))
	row.one = Array(selected)
	_drag(_screen("scout") - Vector2(18, 18), _screen("archer") + Vector2(18, 18))
	row.pair = Array(selected)
	_click(_screen("foe"))
	row.enemy = Array(selected)
	_click(_screen("guard"))
	row.guard = Array(selected)
	var before: int = trace.changes.size()
	_click(covered)
	_click(covered, MOUSE_BUTTON_WHEEL_DOWN)
	_drag(covered, a)
	_drag(a, covered)
	_click(middle, MOUSE_BUTTON_RIGHT)
	_press(KEY_SPACE)
	row.ui_changes = trace.changes.size() - before
	row.after_ui = Array(selected)
	row.after_ui_size = camera.size

	_drag(a, b, false)
	_press(KEY_ESCAPE)
	_button(b, false)
	_press(KEY_ESCAPE)
	row.after_pause = Array(selected)
	if frame == 1:
		_drag(a, b)
	else:
		_drag(b, a)
	row.box = Array(selected)
	if frame == 1:
		# A replacement view keeps the same ID. Hiding it drops that ID.
		var old := current_scene.view_for("archer") as CharacterBody3D
		var copy := old.duplicate()
		old.free()
		player.get_parent().add_child(copy)
		await process_frame
		row.rebound = current_scene.view_for("archer") == copy
		row.after_rebind = Array(selected)
		copy.hide()
		await process_frame
		await process_frame
		row.hidden = Array(selected)
		copy.show()
		_drag(a, b)
	# Capture both ID rings and the live rubber band in the second view.
	if frame == 2:
		_drag(_screen("scout") - Vector2(62, 60), _screen("foe") + Vector2(62, 80), false)
	await process_frame
	await RenderingServer.frame_post_draw
	var file := OS.get_cmdline_user_args()[1].path_join("frame-%d.png" % frame)
	if root.get_texture().get_image().save_png(file) != OK:
		push_error("Missing selection capture")


func _run() -> void:
	bus = root.get_node("SignalBus")
	var bindings := _bindings()
	var main: String = ProjectSettings.get_setting("application/run/main_scene")
	if change_scene_to_file(main) != OK:
		quit(1)
		return
	while current_scene == null:
		await process_frame
	await physics_frame
	await physics_frame
	camera = root.get_camera_3d()
	player = current_scene.view_for("player")
	hud = current_scene.get_node("HUD/Mode")
	selection = current_scene.get_node("HUD/Selection")
	trace.scene = current_scene.scene_file_path
	trace.display = DisplayServer.get_name()
	bus.connect(&"module_selection_changed_3d", _changed)
	bus.connect(&"module_mode_changed_3d", func(previous, mode): trace.modes.append([previous, mode]))
	bus.connect(&"module_mode_action_3d", func(mode, action, point): trace.actions.append([mode, action]))
	bus.connect(&"module_navigate_3d", func(body, point): trace.orders += 1)
	var position := player.global_position
	var view := camera.global_transform
	var original_size := camera.size
	var original_projection := camera.projection
	var original_mask := camera.cull_mask
	var original_hud := hud.text
	_press(KEY_E)
	await _sample(Vector2i(960, 540), 1)
	await _sample(Vector2i(1000, 750), 2)
	# Leave with a pan key and the mouse held. Neither should leak to direct input.
	_key(KEY_W, true)
	await physics_frame
	_press(KEY_E)
	_button(Vector2(400, 200), false)
	await physics_frame
	await physics_frame
	trace.drift = position.distance_to(player.global_position)
	trace.returned = camera == root.get_camera_3d() and camera.global_transform.is_equal_approx(view) \
		and camera.projection == original_projection and is_equal_approx(camera.size, original_size) \
		and camera.cull_mask == original_mask
	trace.bindings = _bindings() == bindings
	trace.hud = not selection.is_visible_in_tree() and original_hud == hud.text
	trace.cleared = Array(selected)
	_key(KEY_W, false)
	_key(KEY_W, true)
	await physics_frame
	await physics_frame
	_key(KEY_W, false)
	var forward := -camera.global_basis.z.slide(Vector3.UP).normalized()
	trace.walk = (player.global_position - position).dot(forward)
	_press(KEY_E)
	_button(Vector2(200, 200), false)
	trace.reopened = Array(selected)
	trace.reset = is_equal_approx(camera.size, trace.windows[0].start_size) and camera.position.x == 0 \
		and camera.get_parent().position.x == 0 and camera.get_parent().position.z == 0
	# A restored actor can be outside the switch. RTS still has a local return.
	player.position = Vector3(1.75, 0, 1)
	await physics_frame
	await physics_frame
	var trigger := current_scene.view_for("rts_switch_0") as Area3D
	trace.outside = not trigger.overlaps_body(player)
	_press(KEY_E)
	print("H21 ", JSON.stringify(trace))
	quit()
