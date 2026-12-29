extends SceneTree
## Worker only. Keep the four firing lanes and all expectations outside the game.
var bus: Node
var world: Node
var pool: Node
var player: CharacterBody3D
var camera: Camera3D
var stage := ""
var ticket := 0
var report := {"shots": {}, "damage": [], "defeats": [], "receipts": [], "feedback": [], "peak": 0}


func _initialize() -> void:
	_run.call_deferred()


func _click() -> void:
	for down in [true, false]:
		var event := InputEventMouseButton.new()
		event.button_index = MOUSE_BUTTON_LEFT
		event.position = Vector2(480, 270)
		event.pressed = down
		Input.parse_input_event(event)
		Input.flush_buffered_events()


func _press(key: Key) -> void:
	for down in [true, false]:
		var event := InputEventKey.new()
		event.keycode = key
		event.physical_keycode = key
		event.pressed = down
		Input.parse_input_event(event)
		Input.flush_buffered_events()


func _aim(direction: Vector3) -> void:
	var basis := camera.global_basis
	var event := InputEventMouseMotion.new()
	event.relative = Vector2(basis.get_euler().y - atan2(-direction.x, -direction.z),
		basis.get_euler().x - asin(direction.normalized().y)) / 0.004
	Input.parse_input_event(event)
	Input.flush_buffered_events()


func _wall() -> void:
	var wall := StaticBody3D.new()
	var shape := CollisionShape3D.new()
	var box := BoxShape3D.new()
	box.size = Vector3(0.02, 3, 2)
	shape.shape = box
	wall.add_child(shape)
	wall.position = Vector3(1.13, 1.5, 0)
	current_scene.add_child(wall)
	report.wall = [wall.position.x, box.size.x]


func _damage(target: String, actor: String, amount: int, hp: int) -> void:
	report.damage.append([stage, target, actor, amount, hp, world.serialize().entities[target].health])
	var fx := current_scene.get_node("FeedbackComponent")
	report.feedback.append(fx._pool[fx._next - 1].id)
	# Try to spend an already consumed ticket inside the actual H15 callback.
	if report.damage.size() <= 4:
		bus.emit_signal(&"module_finish_shot_3d", ticket, "behind")


func _pool_ids() -> Array:
	return pool.get_children().map(func(node): return node.get_instance_id())


func _save_check() -> void:
	# Round-trip a live cooldown longer than the melee limit, without changing the session.
	world._save()
	var data: Dictionary = JSON.parse_string(world._store._payload)
	var copy := world.serialize() as Dictionary
	var modes: Dictionary = world.Extensions.modes()
	var restored: Dictionary = world.Adapter.decode(data, 2, copy, modes, world._replay)
	report.cooldown = restored.get("cooldowns", {}).get("player", 0)
	data.cooldowns.player = 1.0
	report.excess_rejected = world.Adapter.decode(data, 2, copy, modes, world._replay).is_empty()


func _round(label: String, direction: Vector3) -> void:
	stage = label
	_aim(direction)
	var start := camera.global_position
	var tick := Engine.get_physics_frames()
	_click()
	_click() # Same-tick cooldown retry, also when the first shot will miss.
	var active := pool.get_children().filter(func(node): return node.visible)
	if active.size() != 1:
		push_error("Expected one shot at " + stage + ", got " + str(active.size()))
		return
	var shot: Node = active[0]
	ticket = shot.ticket
	if label == "near":
		_save_check()
	var sample := {"ticket": ticket, "owner": shot.shooter == player, "speed": shot.velocity.length(),
		"alignment": shot.velocity.normalized().dot(direction.normalized()),
		"origin_error": start.distance_to(shot.global_position)}
	report.shots[stage] = sample
	# A turn in flight cannot bend the shot or retarget it.
	_aim(Vector3(0, 1, -1))
	for i in 60:
		await physics_frame
		if not shot.visible:
			break
	sample.ticks = Engine.get_physics_frames() - tick
	sample.distance = start.distance_to(shot.global_position)
	sample.active = world._shots.size()
	sample.damage_count = report.damage.size()


func _stress(hz: int) -> void:
	stage = "pool"
	_aim(Vector3(0, 1, -1))
	var before := _pool_ids()
	var first: int = world._next_ticket
	var attempts := 32
	for i in attempts:
		_click()
		var count := pool.get_children().filter(func(node): return node.visible).size()
		report.peak = maxi(report.peak, count)
		if count != world._shots.size():
			push_error("Ticket leak")
		await physics_frame
	for i in hz / 2 + 1:
		await physics_frame
	report.pool = {"attempts": attempts, "launched": world._next_ticket - first,
		"size": pool.get_child_count(), "same": before == _pool_ids(), "tickets": world._shots.size(),
		"visible": pool.get_children().filter(func(node): return node.visible).size()}


func _run() -> void:
	var scenario: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(OS.get_cmdline_user_args()[0]))
	Engine.max_fps = int(scenario.hz)
	Engine.physics_ticks_per_second = int(scenario.hz)
	bus = root.get_node("SignalBus")
	world = root.get_node("WorldState")
	if change_scene_to_file(ProjectSettings.get_setting("application/run/main_scene")) != OK:
		quit(1)
		return
	while current_scene == null:
		await process_frame
	pool = current_scene.get_node("Projectiles")
	player = current_scene.view_for("player")
	camera = root.get_camera_3d()
	_wall()
	bus.connect(&"module_damaged_3d", _damage)
	bus.connect(&"module_defeated_3d", func(target, actor, op): report.defeats.append([target, actor, op]))
	bus.connect(&"module_operation_committed_3d", func(r): report.receipts.append([r.serial, r.operation_id, r.quantity]))
	for i in 5:
		await physics_frame
	report.engine = Engine.get_version_info().string
	report.hz = Engine.physics_ticks_per_second
	report.cap = Engine.max_fps
	report.display = DisplayServer.get_name()
	report.renderer = RenderingServer.get_video_adapter_name()
	_click()
	await physics_frame
	report.capture = [Input.mouse_mode == Input.MOUSE_MODE_CAPTURED,
		current_scene.get_node("HUD/Reticle").visible, world._next_ticket]
	await RenderingServer.frame_post_draw
	var frame := OS.get_cmdline_user_args()[1].path_join("frame-1.png")
	if root.get_texture().get_image().save_png(frame) != OK:
		push_error("Missing first-person frame")
	await physics_frame
	var started := Time.get_ticks_usec()
	var frames := Engine.get_frames_drawn()
	await _round("near", Vector3.FORWARD)
	stage = "melee"
	_press(KEY_SPACE)
	await physics_frame
	await physics_frame
	await _round("far", Vector3.FORWARD)
	await _round("finish", Vector3.FORWARD)
	await _round("wall", Vector3.RIGHT)
	await _round("friendly", Vector3.LEFT)
	await _round("expiry", Vector3.BACK)
	await _round("miss", Vector3(0, 1, -1))
	await _stress(report.hz)
	report.frames = Engine.get_frames_drawn() - frames
	report.elapsed_us = Time.get_ticks_usec() - started
	report.fps = report.frames * 1000000.0 / report.elapsed_us
	var state: Dictionary = world.serialize()
	report.health = {}
	for id in state.entities:
		report.health[id] = state.entities[id].health
	report.journal = state.applied_operations
	_press(KEY_ESCAPE)
	await physics_frame
	report.released = Input.mouse_mode == Input.MOUSE_MODE_VISIBLE and not current_scene.get_node("HUD/Reticle").visible
	await current_scene.get_node("ActionSFX").drain()
	print("H51 ", JSON.stringify(report))
	quit()
