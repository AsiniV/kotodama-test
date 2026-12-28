extends SceneTree
## Worker-only input driver. Report observed geometry, session writes and bus events.
var bus: Node
var world: Node
var player: CharacterBody3D
var report := {"loads": [], "attacks": [], "damage": [], "defeats": [], "views": []}


func _initialize() -> void:
	_run.call_deferred()


func _key(code: Key, down: bool, echo := false) -> void:
	var event := InputEventKey.new()
	event.keycode = code
	event.physical_keycode = code
	event.pressed = down
	event.echo = echo
	Input.parse_input_event(event)
	Input.flush_buffered_events()


func _press(code: Key) -> void:
	_key(code, true)
	_key(code, false)


func _click() -> void:
	for down in [true, false]:
		var event := InputEventMouseButton.new()
		event.button_index = MOUSE_BUTTON_LEFT
		event.position = Vector2(460, 270)
		event.pressed = down
		Input.parse_input_event(event)
		Input.flush_buffered_events()


func _walk(code: Key, ticks: int) -> void:
	_key(code, true)
	for tick in ticks:
		await physics_frame
	_key(code, false)
	await physics_frame
	await physics_frame


func _door(out: bool) -> void:
	await _walk(KEY_S if out else KEY_W, 22)
	await _walk(KEY_D if out else KEY_A, 56)
	_press(KEY_E)
	for tick in 16:
		await physics_frame


func _capture(frame: int) -> void:
	await RenderingServer.frame_post_draw
	var path := OS.get_cmdline_user_args()[1].path_join("frame-%d.png" % frame)
	if root.get_texture().get_image().save_png(path) != OK:
		push_error("Missing melee frame")


func _damage(target: String, actor: String, amount: int, hp: int) -> void:
	var state: Dictionary = world.serialize()
	report.damage.append([target, actor, amount, hp, state.entities[target].health,
		state.applied_operations.has("defeat:" + target)])
	# Same-tick retries from a listener must not cause another hit, even on a different target.
	if report.damage.size() <= 4:
		bus.emit_signal(&"module_request_melee_3d", actor)


func _defeated(target: String, actor: String, op: String) -> void:
	report.defeats.append([target, actor, op, world.serialize().applied_operations.get(op)])


func _sample(stage: String) -> void:
	var state: Dictionary = world.serialize()
	var area := player.get_node("Melee") as Area3D
	var distances := {}
	var overlaps := []
	var health := {}
	for id: String in state.entities:
		if not state.entities[id].has("health"):
			continue
		health[id] = state.entities[id].health
		var body: Node3D = current_scene.view_for(id)
		if body != null and body != player:
			distances[id] = body.global_position.distance_to(player.global_position)
			if area.overlaps_body(body):
				overlaps.append(id)
	var sample := {
		"tick": Engine.get_physics_frames(), "zone": state.zone_snapshot.zone_id,
		"view": player.get_parent().get_meta("zone_id"), "same": current_scene.view_for("player") == player,
		"health": health, "distances": distances, "overlaps": overlaps, "hits": report.damage.size(),
		"items": state.entities.player.inventory, "operations": state.applied_operations.keys(),
		"presses": report.attacks.size(), "hud": current_scene.get_node("HUD/Mode").text,
	}
	var enemy: Node3D = current_scene.view_for("bandit")
	if enemy != null:
		sample.enemy = [enemy.is_visible_in_tree(), enemy.get_node("Collision").disabled, enemy.get_node("Combat").text]
		if stage in ["far", "wounded", "returned"]:
			report.views.append(enemy.get_instance_id())
	report[stage] = sample


func _run() -> void:
	var scenario: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(OS.get_cmdline_user_args()[0]))
	bus = root.get_node("SignalBus")
	world = root.get_node("WorldState")
	bus.connect(&"module_level_loaded", func(id): report.loads.append(id))
	bus.connect(&"module_damaged_3d", _damage)
	bus.connect(&"module_defeated_3d", _defeated)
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
	report.radius = player.get_node("Melee/Collision").shape.radius
	bus.connect(&"module_mode_action_3d", func(mode, action, _pos):
		if action == "attack":
			report.attacks.append([mode, Engine.get_physics_frames()]))

	# Trade within striking distance. Neither input nor a direct request may bypass service mode.
	await _walk(KEY_W, 16)
	await _walk(KEY_A, 39)
	_press(KEY_E)
	_press(KEY_SPACE)
	_click()
	bus.emit_signal(&"module_request_melee_3d", "player")
	_sample("service")
	await _walk(KEY_D, 39)
	await _walk(KEY_S, 16)
	await _door(true)
	_press(KEY_SPACE)
	_sample("far")
	await _walk(KEY_D, 13)
	await _walk(KEY_W, 32)
	_click()
	_sample("friendly")
	await _walk(KEY_S, 19)
	await _walk(KEY_D, 22)
	# The friend is closer than the bandit. The bandit uses the same trusted attack command.
	await _capture(1)
	await physics_frame
	_press(KEY_ESCAPE)
	report.paused = paused
	_click()
	bus.emit_signal(&"module_request_melee_3d", "bandit")
	_press(KEY_ESCAPE)
	_sample("resumed")
	if scenario.loss:
		# The smaller sphere touches the capsule but cannot reach its origin.
		_press(KEY_SPACE)
		_sample("short")
		bus.emit_signal(&"module_request_melee_3d", "bandit")
		for tick in 45:
			await physics_frame
		_click()
		bus.emit_signal(&"module_request_melee_3d", "player")
		_sample("loss")
		report.game_state = root.get_node("StateMachine").get_state_name()
		await _finish(int(scenario.max_frames))
		return
	bus.emit_signal(&"module_request_melee_3d", "bandit")
	_sample("incoming")
	_key(KEY_SPACE, true)
	_sample("hit")
	for tick in 24:
		await physics_frame
	_click()
	_sample("cooldown")
	for tick in 20:
		await physics_frame
	_key(KEY_SPACE, true, true)
	_key(KEY_SPACE, false)
	_sample("held")
	_click()
	_sample("recovered")
	await _walk(KEY_A, 35)
	await _walk(KEY_S, 13)
	await _door(false)
	_sample("away")
	await _door(true)
	_sample("wounded")

	# Both opponents are now in the sphere. The last point of damage must not spill over.
	await _walk(KEY_D, 22)
	await _walk(KEY_S, 34)
	_sample("pair")
	_press(KEY_SPACE)
	for tick in 45:
		await physics_frame
	_sample("defeat")
	await _walk(KEY_W, 34)
	await _walk(KEY_A, 22)
	await _door(false)
	_sample("left")
	await _door(true)
	await _walk(KEY_D, 35)
	await _walk(KEY_W, 13)
	_press(KEY_SPACE)
	bus.emit_signal(&"module_request_melee_3d", "bandit")
	_sample("returned")
	await _finish(int(scenario.max_frames))


func _finish(frame: int) -> void:
	report.journal = world.serialize().applied_operations
	await _capture(frame)
	print("H15 ", JSON.stringify(report))
	quit()
