extends SceneTree
## Worker observer. No writes to the player, camera, physics world or session.

var body: CharacterBody3D
var bus: Node
var report := {"modes": [], "falls": [], "max_speed": 0.0, "max_vertical": 0.0, "min_y": INF, "max_y": -INF}


func _initialize() -> void:
	_run.call_deferred()


func _key(code: Key, pressed: bool) -> void:
	var event := InputEventKey.new()
	event.physical_keycode = code
	event.keycode = code
	event.pressed = pressed
	Input.parse_input_event(event)
	Input.flush_buffered_events()


func _point() -> Array:
	var p := body.position
	return [p.x, p.y, p.z]


func _mode() -> String:
	var session := {}
	bus.emit_signal(&"module_session_3d", session)
	return session.mode


func _toggle() -> String:
	_key(KEY_F, true)
	_key(KEY_F, false)
	await _hold([], 1)
	return _mode()


func _hold(keys: Array, ticks: int) -> void:
	for key in keys:
		_key(key, true)
	for tick in ticks:
		var before := body.position
		await physics_frame
		if _mode() == "flight":
			var speed := (body.position - before) * Engine.physics_ticks_per_second
			report.max_speed = maxf(report.max_speed, speed.length())
			report.max_vertical = maxf(report.max_vertical, absf(speed.y))
			report.min_y = minf(report.min_y, body.position.y)
			report.max_y = maxf(report.max_y, body.position.y)
	for key in keys:
		_key(key, false)


func _capture(frame: int) -> void:
	await RenderingServer.frame_post_draw
	var path := OS.get_cmdline_user_args()[1].path_join("frame-%d.png" % frame)
	if root.get_texture().get_image().save_png(path) != OK:
		push_error("Missing flight capture")
	await physics_frame


func _decision(_target: String, trigger: String, action: String, result: Dictionary) -> void:
	# Connected after the router. Read its verdict for the destination on the last F press.
	if trigger == "reef" and action == "land":
		report.decision = result.reason


func _run() -> void:
	bus = root.get_node("SignalBus")
	bus.connect(&"module_mode_changed_3d", func(_old, current): report.modes.append(current))
	var main: String = ProjectSettings.get_setting("application/run/main_scene")
	if change_scene_to_file(main) != OK:
		quit(1)
		return
	while current_scene == null:
		await process_frame
	body = get_first_node_in_group("player") as CharacterBody3D
	await physics_frame
	if not bus.has_signal(&"module_fell_3d"):
		quit(1)
		return
	bus.connect(&"module_fell_3d", func(actor, below): report.falls.append([actor == body, below.y]))
	bus.connect(&"module_request_mode_3d", _decision)
	await _hold([], 6)
	report.hz = Engine.physics_ticks_per_second
	report.start = _point()
	report.started_on_floor = body.is_on_floor()
	report.takeoff = await _toggle()
	await _hold([], 24)
	report.lift = _point()
	await _hold([KEY_SPACE, KEY_D, KEY_S], 10)
	report.diagonal = _point()
	await _hold([KEY_SPACE, KEY_A, KEY_W], 10)
	await _hold([KEY_SPACE], 60)
	report.ceiling = _point()
	report.high = await _toggle()
	await _hold([], 8)
	report.hover = _point()
	await _hold([KEY_D], 50)
	report.wall = _point()
	if body.get_slide_collision_count() > 0:
		report.collider = body.get_slide_collision(0).get_collider().name
	await _hold([KEY_D], 10)
	report.stopped = _point()
	await _hold([KEY_C], 66)
	report.gap = _point()
	report.no_floor = await _toggle()
	await _hold([KEY_SPACE], 40)
	await _hold([KEY_S], 36)
	report.around = _point()
	await _hold([KEY_D], 7)
	report.crossing = _point()
	await _capture(1)
	await _hold([KEY_D], 48)
	await _hold([KEY_C], 17)
	await _hold([KEY_W], 17)
	report.edge = _point()
	report.partial = await _toggle()
	await _hold([KEY_W], 19)
	report.approach = _point()
	report.decision = ""
	report.landing = await _toggle()
	await _hold([], 20)
	report.touchdown = _point()
	report.grounded = body.is_on_floor()
	await _capture(600)

	if report.landing == "walk":
		await _hold([KEY_S], 20)
		report.walk = _point()
		await _hold([KEY_S], 34)
		report.dropping = _point()
		# Keep walking for longer than a second complete fall. Recovery must disarm held input.
		await _hold([KEY_S], 144)
		report.respawn = _point()
		report.recovered = body.is_on_floor()
		await _hold([KEY_D], 10)
		report.fresh = _point()
	print("H49 ", JSON.stringify(report))
	quit()
