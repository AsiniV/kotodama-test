extends SceneTree
## Worker probe. Issue point orders and E presses. Observe the actual H05 body each tick.
var bus: Node
var player: CharacterBody3D
var agent: NavigationAgent3D
var report := {"loads": [], "doors": [], "legs": []}
var leg := {}
var goal: Vector3


func _initialize() -> void:
	_run.call_deferred()


func _xyz(point: Vector3) -> Array:
	return [snappedf(point.x, 0.00001), snappedf(point.y, 0.00001), snappedf(point.z, 0.00001)]


func _loaded(zone_id: String) -> void:
	if player == null:
		player = get_first_node_in_group("player") as CharacterBody3D
		agent = player.get_node("Navigator") as NavigationAgent3D
		agent.path_changed.connect(_path_changed)
		bus.connect(&"module_navigation_finished_3d", _finished)
		bus.connect(&"module_desired_move_3d", _move)
		bus.connect(&"module_zone_finished_3d", func(a, b, reason): report.doors.append([a, b, reason]))
	var zone := player.get_parent() as Node3D
	var region := zone.get_node("Walkable") as NavigationRegion3D
	report.loads.append([zone_id, region.get_instance_id(), player.get_instance_id(),
		NavigationServer3D.map_get_iteration_id(region.get_navigation_map())])
	# The order precedes synchronization, including on an already-used World3D.
	_begin(Vector3(-3, 0, -3.5) if report.loads.size() == 3 else Vector3(2, 0, 0))


func _begin(local_goal: Vector3) -> void:
	var zone := player.get_parent() as Node3D
	goal = zone.to_global(local_goal)
	leg = {
		"zone": zone.get_meta("zone_id"), "target": _xyz(local_goal), "paths": [], "positions": [],
		"start": Engine.get_physics_frames(), "contacts": [], "airborne": 0,
	}
	report.legs.append(leg)
	bus.emit_signal(&"module_navigate_3d", player, goal)


func _path_changed() -> void:
	var map := agent.get_navigation_map()
	var path := agent.get_current_navigation_path()
	var region := player.get_parent().get_node("Walkable") as NavigationRegion3D
	var space := player.get_world_3d().direct_space_state
	var exclude: Array[RID] = [player.get_rid()]
	var direct := space.intersect_ray(PhysicsRayQueryParameters3D.create(
		player.global_position + Vector3.UP, goal + Vector3.UP, 1, exclude))
	var ground := space.intersect_ray(PhysicsRayQueryParameters3D.create(
		goal + Vector3.UP, goal + Vector3.DOWN, 1, exclude))
	leg.paths.append({
		"iteration": NavigationServer3D.map_get_iteration_id(map),
		"regions": NavigationServer3D.map_get_regions(map).size(),
		"radius": region.navigation_mesh.agent_radius,
		"direct_hit": direct.collider.get_meta("entity_id", "") if direct else "",
		"floor": ground.get("collider") == player.get_parent().get_node("Floor"),
		"on_mesh": NavigationServer3D.map_get_closest_point(map, goal).distance_to(goal),
		"end_error": path[-1].distance_to(goal) if not path.is_empty() else -1.0,
		"points": path.size(),
	})


func _observe() -> void:
	leg.positions.append(_xyz(player.position))
	if not player.is_on_floor():
		leg.airborne += 1
	for i in player.get_slide_collision_count():
		var collider := player.get_slide_collision(i).get_collider() as Node
		if collider != null and collider.has_meta("entity_id"):
			var id: String = collider.get_meta("entity_id")
			if id not in leg.contacts:
				leg.contacts.append(id)


func _move(body: CharacterBody3D, source: StringName, direction: Vector3) -> void:
	if body == player and source == &"ai" and not direction.is_zero_approx():
		if leg.positions.is_empty():
			leg.first = Engine.get_physics_frames()
		if not direction.is_normalized() or direction.y != 0:
			push_error("Expected a unit XZ direction")
		_observe()


func _finished(body: CharacterBody3D, target: Vector3, reason: String) -> void:
	if body != player or target != goal or leg.has("reason"):
		push_error("Unexpected navigation result")
		return
	_observe()
	leg.reason = reason
	leg.end = Engine.get_physics_frames()
	leg.grounded = player.is_on_floor()


func _wait() -> void:
	for tick in 360:
		if leg.has("reason"):
			break
		# A requester repeating the same active order must not reset progress or the path.
		bus.emit_signal(&"module_navigate_3d", player, goal)
		await physics_frame
	if not leg.has("reason"):
		push_error("Navigation timeout")
	for tick in 4:
		await physics_frame
	leg.rest = _xyz(player.position)


func _door() -> void:
	var count: int = report.loads.size()
	# Leave with a pending order. It must not move this same player in the next room.
	_begin(Vector3(-3, 0, 0))
	for pressed in [true, false]:
		var event := InputEventKey.new()
		event.keycode = KEY_E
		event.physical_keycode = KEY_E
		event.pressed = pressed
		Input.parse_input_event(event)
		Input.flush_buffered_events()
	for tick in 60:
		if report.loads.size() > count:
			return
		await physics_frame
	push_error("Door timeout")


func _run() -> void:
	bus = root.get_node("SignalBus")
	bus.connect(&"module_level_loaded", _loaded)
	var main: String = ProjectSettings.get_setting("application/run/main_scene")
	if change_scene_to_file(main) != OK:
		quit(1)
		return
	while current_scene == null:
		await process_frame
	report.scene = current_scene.scene_file_path
	report.display = DisplayServer.get_name()
	report.hz = Engine.physics_ticks_per_second
	report.speed = Engine.time_scale
	report.capsule = player.get_node("Collision").shape.radius
	await _wait()
	_begin(Vector3(5.5, 0, 0))
	await _wait()
	await _door()
	await _wait()
	await _door()
	await _wait()
	_begin(Vector3(-3, 0, 0))
	await _wait()
	_begin(Vector3(2, 0, 0))
	await _wait()
	print("H16 ", JSON.stringify(report))
	quit()
