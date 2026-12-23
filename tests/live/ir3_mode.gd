extends SceneTree
## Worker-only observer. Drive the main scene with real keys, mouse events and SignalBus requests.
var bus: Node
var state: Node
var player: CharacterBody3D
var camera: Camera3D
var room: Node
var router: Node
var bindings: Dictionary
var changes := []
var actions := []
var report := {"steps": []}


func _initialize() -> void:
	_run.call_deferred()


func _key(code: Key, pressed: bool, echo := false) -> void:
	var event := InputEventKey.new()
	event.keycode = code
	event.physical_keycode = code
	event.pressed = pressed
	event.echo = echo
	Input.parse_input_event(event)
	Input.flush_buffered_events()


func _press(code: Key) -> void:
	_key(code, true)
	_key(code, true, true)
	_key(code, false)


func _mouse(pressed: bool) -> void:
	var event := InputEventMouseButton.new()
	event.button_index = MOUSE_BUTTON_LEFT
	event.position = Vector2(460, 270)
	event.pressed = pressed
	Input.parse_input_event(event)
	Input.flush_buffered_events()


func _click() -> void:
	_mouse(true)
	_mouse(false)


func _bindings() -> Dictionary:
	var result := {}
	for key in InputMap.get_actions():
		var events := []
		for event in InputMap.action_get_events(key):
			events.append([event.get_instance_id(), event.as_text()])
		result[key] = [InputMap.action_get_deadzone(key), events]
	return result


func _request(target: String, trigger := "switch", action := "interact") -> Dictionary:
	var result := {}
	bus.emit_signal(&"module_request_mode_3d", target, trigger, action, result)
	return result


func _changed(previous: String, current: String) -> void:
	changes.append([previous, current])
	if changes.size() == 1:
		report.reentrant = _request(previous)


func _inspect() -> Dictionary:
	var handlers := []
	for node in current_scene.find_children("*", "Node", true, false):
		if node.is_processing_unhandled_input() and node.can_process():
			handlers.append(node)
	var cameras := current_scene.find_children("*", "Camera3D", true, false)
	var label := room.get_node("HUD/Mode") as Label
	var tokens := room.get_node("HUD/Tokens") as Label
	return {
		"room": current_scene == room and room.view_for("player") == player,
		"camera": cameras == [camera] and camera.is_current() and root.get_camera_3d() == camera,
		"projection": camera.projection,
		"ui": label.text if label.is_visible_in_tree() else "",
		"tokens": tokens.is_visible_in_tree(),
		"router": handlers == [router] and bus.get_signal_connection_list(&"module_request_mode_3d").size() == 1,
		"bindings": _bindings() == bindings,
		"state": state.get_state_name(),
		"events": actions.size(),
	}


func _capture(frame: int) -> void:
	await RenderingServer.frame_post_draw
	var file := OS.get_cmdline_user_args()[1].path_join("frame-%d.png" % frame)
	if root.get_texture().get_image().save_png(file) != OK:
		push_error("Missing mode capture")


func _pause() -> void:
	var start := player.position
	_key(KEY_W, true)
	bus.emit_signal(&"module_desired_move_3d", player, &"player", Vector3.FORWARD)
	_press(KEY_ESCAPE)
	report.paused = paused and state.is_game_paused()
	var before := actions.size()
	_click()
	_press(KEY_E)
	report.paused_request = _request("overview")
	await process_frame
	_press(KEY_ESCAPE)
	await physics_frame
	await physics_frame
	report.resumed = not paused and state.is_game_active()
	report.pause_drift = start.distance_to(player.position)
	report.pause_events = actions.size() - before
	_key(KEY_W, false)


func _run() -> void:
	bus = root.get_node("SignalBus")
	state = root.get_node("StateMachine")
	var world := root.get_node("WorldState")
	bindings = _bindings()
	var main: String = ProjectSettings.get_setting("application/run/main_scene")
	if change_scene_to_file(main) != OK:
		quit(1)
		return
	while current_scene == null:
		await process_frame
	await physics_frame
	await physics_frame
	room = current_scene
	player = room.view_for("player")
	router = room.get_node("GameModeManager")
	camera = root.get_camera_3d()
	bus.connect(&"module_mode_changed_3d", _changed)
	bus.connect(&"module_mode_action_3d", func(mode, action, pos): actions.append([mode, action, pos.x, pos.y]))
	var initial := var_to_bytes(world.serialize())
	var overview := camera.global_transform
	report.scene = room.scene_file_path
	report.initial = _inspect()

	# A pointer mode cannot grant an H06 token even if the body is in reach.
	bus.emit_signal(&"module_interact_target_3d", "panel", "player")
	report.locked = _request("direct", "panel", "inspect")
	report.wrong_action = _request("direct", "switch", "attack")
	report.unknown = _request("unknown")
	_key(KEY_SPACE, true)
	_click()
	_key(KEY_SPACE, false)
	report.failed = _request("unavailable", "console", "inspect")
	_click()
	report.rollback = camera.global_transform.is_equal_approx(overview)
	report.after_failure = _inspect()

	state.enter_menu()
	_click()
	_press(KEY_E)
	report.menu = _request("direct")
	report.menu_events = actions.size()
	state.start_game()
	var held_at := Vector3.ZERO
	for index in range(1, 21):
		_press(KEY_E)
		await physics_frame
		if index == 1:
			await _pause()
			var origin := player.position
			var start := camera.global_position
			_key(KEY_W, true)
			for tick in 4:
				await physics_frame
			await _capture(1)
			held_at = player.position
			var movement := held_at - origin
			report.walk = movement.length()
			report.follow_error = movement.distance_to(camera.global_position - start)
			# Queue a late H05 order, then leave both W and the primary button down.
			bus.emit_signal(&"module_desired_move_3d", player, &"player", Vector3.FORWARD)
			_mouse(true)
		else:
			if index == 2:
				_mouse(true)
				_mouse(false)
				report.overview_restored = camera.global_transform.is_equal_approx(overview)
			if index == 3:
				_key(KEY_W, true, true)
				await physics_frame
				await physics_frame
				report.held_drift = held_at.distance_to(player.position)
				# A suppressed W must not cancel a fresh S on the same axis.
				_key(KEY_S, true)
				await physics_frame
				await physics_frame
				_key(KEY_S, false)
				report.reverse_walk = player.position.z - held_at.z
				_key(KEY_W, false)
				var released := player.position
				_key(KEY_W, true)
				await physics_frame
				await physics_frame
				_key(KEY_W, false)
				report.fresh_walk = released.z - player.position.z
			_click()
		report.steps.append(_inspect())
	await _capture(20)
	report.changes = changes
	report.actions = actions
	report.world_unchanged = initial == var_to_bytes(world.serialize())
	print("H08 ", JSON.stringify(report))
	quit()
