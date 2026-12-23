extends SceneTree
## Worker-only observer. Drive the real bindings and SignalBus, never the player's transform.

var body: CharacterBody3D
var bus: Node
var spawn_y: float
var off_floor := 0
var max_height := 0.0
var max_step := 0.0
var late_order := false
var late_count := 0


func _initialize() -> void:
	_run.call_deferred()


func _on_loaded(_zone: String) -> void:
	# Several physics steps can run before the first rendered frame.
	var player := get_first_node_in_group("player") as CharacterBody3D
	spawn_y = player.global_position.y


func _key(code: Key, pressed: bool) -> void:
	var event := InputEventKey.new()
	event.keycode = code
	event.physical_keycode = code
	event.pressed = pressed
	Input.parse_input_event(event)
	Input.flush_buffered_events()


func _after_input(target: CharacterBody3D, source: StringName, _direction: Vector3) -> void:
	# Connected after the executor. Also test a conflicting order arriving last.
	if late_order and source == &"player":
		late_count += 1
		bus.emit_signal(&"module_desired_move_3d", target, &"ai", Vector3.BACK)


func _measure(ticks: int, order := Vector3.ZERO) -> Array:
	var start := body.global_position
	for tick in ticks:
		var before := body.global_position
		if not order.is_zero_approx():
			bus.emit_signal(&"module_desired_move_3d", body, &"ai", order)
		await physics_frame
		if not body.is_on_floor():
			off_floor += 1
		max_height = maxf(max_height, absf(body.global_position.y))
		max_step = maxf(max_step, before.distance_to(body.global_position))
	var delta := body.global_position - start
	return [delta.x, delta.z]


func _run() -> void:
	bus = root.get_node("SignalBus")
	bus.connect(&"module_level_loaded", _on_loaded)
	var main: String = ProjectSettings.get_setting("application/run/main_scene")
	if change_scene_to_file(main) != OK:
		quit(1)
		return
	while current_scene == null:
		await process_frame
	body = current_scene.get_node(current_scene.get("player_path")) as CharacterBody3D
	bus.connect(&"module_desired_move_3d", _after_input)
	var view := root.get_camera_3d().get_parent() as Node3D
	await physics_frame
	var report := {"hz": Engine.physics_ticks_per_second, "spawn_y": spawn_y}
	for tick in 60:
		if body.is_on_floor():
			break
		await physics_frame
	report.landed_y = body.global_position.y

	# Keep W pressed through the camera turn. Use the same duration for every free leg.
	_key(KEY_W, true)
	report.forward_22 = await _measure(20)
	view.rotation_degrees.y = 112
	report.forward_112 = await _measure(20)
	_key(KEY_D, true)
	report.diagonal_112 = await _measure(20)
	_key(KEY_W, false)
	_key(KEY_D, false)
	report.release = await _measure(10)

	view.rotation_degrees.y = 0
	report.ai = await _measure(20, Vector3(8, 10, 0))
	report.expired = await _measure(10)
	bus.emit_signal(&"module_desired_move_3d", body, &"ai", Vector3(INF, 0, 0))
	bus.emit_signal(&"module_desired_move_3d", body, &"unknown", Vector3.RIGHT)
	report.invalid = await _measure(1)
	_key(KEY_D, true)
	report.aligned = await _measure(20, Vector3.RIGHT)
	report.ai_first = await _measure(20, Vector3.BACK)
	late_order = true
	report.ai_last = await _measure(20)
	report.late_count = late_count
	late_order = false

	await _measure(100)
	report.wall_x = body.global_position.x
	report.blocked = await _measure(20)
	for i in body.get_slide_collision_count():
		var hit := body.get_slide_collision(i)
		if hit.get_collider() == body.get_parent().get_node("East"):
			report.wall = "East"
	_key(KEY_D, false)
	report.off_floor = off_floor
	report.max_height = max_height
	report.max_step = max_step
	print("H05 ", JSON.stringify(report))
	quit()
