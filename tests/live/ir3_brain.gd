extends SceneTree
## Worker-only observer. Use real E and right clicks. H16 moves the player between fixtures.
var bus: Node
var world: Node
var player: CharacterBody3D
var report := {"loads": [], "doors": [], "hits": [], "orders": [], "changes": [],
	"steps": 0, "moving": 0, "max_step": 0.0, "max_requests": 0, "delta_error": 0.0,
	"conflicts": [], "work_ticks": 0}
var observed: CharacterBody3D
var previous: Vector3
var last := []
var requests := 0
var remaining := 2400.0


func _initialize() -> void:
	_run.call_deferred()


func _xyz(p: Vector3) -> Array:
	return [snappedf(p.x, 0.00001), snappedf(p.y, 0.00001), snappedf(p.z, 0.00001)]


func _key(code: Key) -> void:
	for down in [true, false]:
		var event := InputEventKey.new()
		event.keycode = code
		event.physical_keycode = code
		event.pressed = down
		Input.parse_input_event(event)
		Input.flush_buffered_events()


func _send(goal: Vector3) -> void:
	for down in [true, false]:
		var event := InputEventMouseButton.new()
		event.button_index = MOUSE_BUTTON_RIGHT
		event.position = root.get_camera_3d().unproject_position(goal)
		event.pressed = down
		Input.parse_input_event(event)
		Input.flush_buffered_events()


func _walk(point: Vector3) -> void:
	bus.emit_signal(&"module_navigate_3d", player, point)
	for tick in 180:
		await physics_frame
		if player.global_position.distance_to(point) <= 0.1:
			await physics_frame
			return
	push_error("Player did not arrive at %s" % point)


func _door() -> void:
	var count: int = report.loads.size()
	var old: WeakRef = weakref(observed)
	_key(KEY_E)
	for tick in 60:
		await physics_frame
		if report.loads.size() > count:
			report.doors.append([old.get_ref() == null, bus.get_signal_connection_list(&"module_navigate_3d").size()])
			return
	push_error("Door timeout")


func _load(zone: String) -> void:
	report.loads.append(zone)


func _move(body: CharacterBody3D, source: StringName, direction: Vector3) -> void:
	if body == observed and source == &"brain" and not direction.is_zero_approx():
		requests += 1


func _finished(body: CharacterBody3D, goal: Vector3, reason: String) -> void:
	if body == observed:
		report.orders.append([body.get_meta("entity_id"), _xyz(goal), reason, _xyz(body.position)])


func _damage(target: String, actor: String, amount: int, hp: int) -> void:
	var attacker: Node3D = current_scene.view_for(actor)
	var friend: Node3D = current_scene.view_for("friend")
	report.hits.append([Engine.get_physics_frames(), target, actor, amount, hp,
		attacker.position.distance_to(current_scene.view_for(target).position),
		attacker.position.distance_to(friend.position), attacker.get_node("Melee").overlaps_body(friend)])


func _sample() -> Dictionary:
	var nav := observed.get_node("Navigator")
	var order: Dictionary = world.serialize().order
	return {
		"tick": Engine.get_physics_frames(), "id": observed.get_meta("entity_id"), "body": observed.get_instance_id(),
		"state": nav.State.keys()[nav.state], "source": nav.source, "target": nav.target_id,
		"position": _xyz(observed.position), "order": order.status, "ms": snappedf(order.remaining_ms, 0.001),
	}


func _observe() -> void:
	if not is_instance_valid(current_scene) or report.loads.is_empty():
		return
	var actor: CharacterBody3D = current_scene.view_for("worker" if report.loads.back() == "cafe" else "wolf")
	if actor == null:
		return
	var same := actor == observed
	observed = actor
	var sample := _sample()
	if sample.ms < remaining:
		report.work_ticks += 1
		if sample.state != "WORK" and sample.order != "ready":
			report.conflicts.append(sample)
	remaining = sample.ms
	if same:
		# get_position_delta() measures only the last move_and_slide, unlike the net displacement.
		var step := actor.position - previous
		report.steps += 1
		report.max_step = maxf(report.max_step, step.length())
		report.max_requests = maxi(report.max_requests, requests)
		report.delta_error = maxf(report.delta_error, step.distance_to(actor.get_position_delta()))
		if step.length() > 0.001:
			report.moving += 1
			if requests != 1 or sample.state != "MOVE":
				report.conflicts.append(sample)
	requests = 0
	previous = actor.position
	var key := [sample.body, sample.state, sample.source, sample.target]
	if key != last:
		report.changes.append(sample)
		last = key


func _wait_state(state: String, intent: String, limit := 200) -> void:
	for tick in limit:
		await physics_frame
		var sample := _sample()
		if sample.state == state and sample.source == intent:
			return
	push_error("Expected %s %s, saw %s" % [state, intent, _sample()])


func _run() -> void:
	bus = root.get_node("SignalBus")
	world = root.get_node("WorldState")
	bus.connect(&"module_level_loaded", _load)
	bus.connect(&"module_damaged_3d", _damage)
	if change_scene_to_file(ProjectSettings.get_setting("application/run/main_scene")) != OK:
		quit(1)
		return
	while current_scene == null:
		await process_frame
	report.scene = current_scene.scene_file_path
	report.display = DisplayServer.get_name()
	report.hz = Engine.physics_ticks_per_second
	report.speed = Engine.time_scale
	bus.connect(&"module_navigation_finished_3d", _finished)
	bus.connect(&"module_desired_move_3d", _move)
	player = current_scene.view_for("player")
	physics_frame.connect(_observe)
	await _walk(Vector3(-1.7, 0, 0))
	_key(KEY_E)
	await _wait_state("WORK", "work")
	report.start = _sample()
	await _walk(Vector3(3, 0, 0))
	# Try both raw H05 sources during work. Neither may displace a managed body.
	for source in [&"player", &"ai"]:
		bus.emit_signal(&"module_desired_move_3d", observed, source, Vector3.RIGHT)
	await physics_frame
	report.working = _sample()
	_key(KEY_ESCAPE)
	report.paused = paused
	_send(Vector3(3, 0, -2))
	_key(KEY_ESCAPE)
	report.resumed = _sample()
	_send(Vector3(2, 0, 2))
	await _wait_state("MOVE", "player")
	report.sent = _sample()
	await _wait_state("MOVE", "work")
	report.returning = _sample()
	await _wait_state("WORK", "work")
	report.back = _sample()
	for tick in 10:
		await physics_frame
	report.restarted = _sample()
	# Leave mid-command. The next view should resume cooking without inheriting the point.
	_send(Vector3(3, 0, 2))
	await _wait_state("MOVE", "player")
	await _door()
	await _wait_state("MOVE", "combat")
	report.chase = _sample()
	bus.emit_signal(&"module_navigate_3d", observed, Vector3(-3, 0, 0))
	await _walk(Vector3(-3, 0, 0))
	report.attack = _sample()
	await _door()
	await _wait_state("WORK", "work")
	report.rebuilt = _sample()
	await _wait_state("IDLE", "")
	report.ready = _sample()
	report.stock = world.serialize().entities.player.inventory
	report.journal = world.serialize().applied_operations.keys()
	await _walk(Vector3(3, 0, 0))
	await _door()
	await _walk(Vector3(-3, 0, 0))
	report.before_loss = _sample()
	var victim: Node = current_scene.view_for("guard")
	var ref: WeakRef = weakref(victim)
	victim.queue_free()
	await physics_frame
	await physics_frame
	report.dropped = _sample()
	for tick in 65:
		await physics_frame
	report.removed = ref.get_ref() == null and current_scene.view_for("guard") == null
	report.lost = _sample()
	report.friend_hp = world.serialize().entities.friend.health
	report.player_hp = world.serialize().entities.player.health
	print("H17 ", JSON.stringify(report))
	quit()
