extends "res://scripts/bot_player/build_driver.gd"
## Worker only. Reuse H24's real viewport input helpers and native WorldState.
const GAP := Vector3(3, 0, 0.5)
const BENCH := Vector3(-2, 0, 0.5)
const SIDE := Vector3(-2, 0, -1.5)
const START := Vector3(-5, 0, 0.5)
const GOAL := Vector3(5, 0, 0.5)
var report := {"events": [], "edits": []}
var worker: CharacterBody3D
var region: NavigationRegion3D
var leg := {}
var file_name: String


func _bind_room() -> void:
	bus.connect(&"module_build_3d", _build_receipt)
	bus.connect(&"module_edit_build_3d", _edit_receipt)
	worker = current_scene.view_for("worker")
	region = player.get_parent().get_node("Walkable")
	worker.get_node("Navigator").path_changed.connect(_path)


func _reload(original := "") -> void:
	bus.disconnect(&"module_build_3d", _build_receipt)
	bus.disconnect(&"module_edit_build_3d", _edit_receipt)
	var script: Script = world.get_script()
	unload_current_scene()
	world.free()
	var machine := root.get_node("StateMachine")
	machine.change_state(machine.GameState.MENU)
	# Rewind one unmodified H19 save to repeat the trip from identical feet.
	if not original.is_empty():
		var file := FileAccess.open(file_name, FileAccess.WRITE)
		file.store_string(original)
		file.close()
	world = script.new()
	world.name = "WorldState"
	root.add_child(world)
	await _load_room()
	_bind_room()
	await _settle()


func _xz(point: Vector3) -> Array:
	return [snappedf(point.x, 0.0001), snappedf(point.z, 0.0001)]


func _iteration() -> int:
	return NavigationServer3D.map_get_iteration_id(region.get_navigation_map())


func _state() -> Dictionary:
	var snapshot := _snapshot()
	var zone := player.get_parent() as Node3D
	var path := NavigationServer3D.map_get_path(region.get_navigation_map(), zone.to_global(START), zone.to_global(GOAL), true)
	var route := []
	for point in path:
		route.append(_xz(zone.to_local(point)))
	return {"coins": _wallet(), "bodies": snapshot.bodies, "route": route,
		"placements": world.serialize().placements, "journal": snapshot.journal}


func _build_receipt(_at: Vector3, _turn: int, commit: bool, result: Dictionary) -> void:
	if commit:
		report.events.append(["build", result.reason, _wallet()])


func _edit_receipt(action: String, _id: String, _at: Vector3, _turn: int, commit: bool, result: Dictionary) -> void:
	if commit:
		report.events.append([action, result.reason, _wallet()])


func _notification_built(record: Dictionary) -> void:
	report.edits.append([record.action, record.instance_id, _wallet()])


func _right_click(point: Vector3) -> void:
	for down in [true, false]:
		var event := InputEventMouseButton.new()
		event.position = _screen(point)
		event.button_index = MOUSE_BUTTON_RIGHT
		event.pressed = down
		_send(event)
	await _settle()


func _rejected_click(point: Vector3) -> Dictionary:
	await _hover(point)
	var before := var_to_bytes(world.serialize())
	var old := region.navigation_mesh
	var iteration := _iteration()
	var preview := _preview()
	_click(_screen(point))
	await _settle()
	return {"preview": preview.text, "after": _preview().text,
		"unchanged": before == var_to_bytes(world.serialize()),
		"same_map": region.navigation_mesh == old and iteration == _iteration(), "state": _state()}


func _path() -> void:
	if leg.is_empty():
		return
	var route := []
	for point in worker.get_node("Navigator").get_current_navigation_path():
		route.append(_xz(player.get_parent().to_local(point)))
	leg.paths.append(route)


func _finished(body: CharacterBody3D, _target: Vector3, reason: String) -> void:
	if body == worker:
		leg.reason = reason


func _travel(goal: Vector3) -> Dictionary:
	leg = {"positions": [], "paths": [], "contacts": 0, "airborne": 0}
	bus.emit_signal(&"module_navigate_3d", worker, player.get_parent().to_global(goal))
	for tick in 360:
		leg.positions.append(_xz(worker.position))
		if tick == 64 and not report.has("outbound"):
			_capture(2)
		if not worker.is_on_floor():
			leg.airborne += 1
		for i in worker.get_slide_collision_count():
			if worker.get_slide_collision(i).get_collider() != player.get_parent().get_node("Floor"):
				leg.contacts += 1
		if leg.has("reason"):
			break
		await physics_frame
	return leg


func _retry(id: String) -> String:
	var before := var_to_bytes(world.serialize())
	var mesh := region.navigation_mesh
	var result := {}
	bus.emit_signal(&"module_edit_build_3d", "remove_build", id, Vector3.ZERO, 0, true, result)
	if before != var_to_bytes(world.serialize()) or region.navigation_mesh != mesh:
		return "changed"
	return result.reason


func _reroute() -> void:
	# Issue exactly one H16 order, then interrupt the straight path with a second
	# bench. Observe the same active agent until its new path finishes.
	var agent := player.get_node("Navigator") as NavigationAgent3D
	var trace := {"paths": [], "positions": [], "reason": "timeout"}
	agent.path_changed.connect(func():
		var route := []
		for step in agent.get_current_navigation_path():
			route.append(_xz(player.get_parent().to_local(step)))
		trace.paths.append([_iteration(), route])
	)
	bus.connect(&"module_navigation_finished_3d", func(body, _target, reason):
		if body == player:
			trace.reason = reason
	)
	bus.emit_signal(&"module_navigate_3d", player, player.get_parent().to_global(Vector3(1, 0, 2.5)))
	for tick in 240:
		trace.positions.append(_xz(player.position))
		if tick == 8:
			_click(_screen(Vector3(-2, 0, 2.5)))
		if trace.reason != "timeout":
			break
		await physics_frame
	report.reroute = trace


func _run() -> void:
	bus = root.get_node("SignalBus")
	world = root.get_node("WorldState")
	await _load_room()
	_bind_room()
	file_name = "user://kotodama.ir3." + world.serialize().world_id.sha256_text()
	report.scene = current_scene.scene_file_path
	report.display = DisplayServer.get_name()
	report.hz = Engine.physics_ticks_per_second
	report.radius = worker.get_node("Collision").shape.radius
	report.bake = region.navigation_mesh.agent_radius
	report.yaw = roundi(player.get_parent().rotation_degrees.y)
	bus.connect(&"module_built_3d", _notification_built)
	bus.connect(&"module_navigation_finished_3d", _finished)
	_press(KEY_E)
	await _settle()
	report.initial = _state()
	# Drop the installer after a valid preview. The ledger must remain untouched.
	var installer: Callable = bus.get_signal_connection_list(&"module_install_build_3d")[0].callable
	bus.disconnect(&"module_install_build_3d", installer)
	report.aborted = await _rejected_click(BENCH)
	bus.connect(&"module_install_build_3d", installer)
	report.blocked = await _rejected_click(GAP)
	await _capture(1)
	_click(_screen(BENCH))
	await _settle()
	report.placed = _state()
	await _right_click(BENCH)
	report.blocked_move = await _rejected_click(GAP)
	await _right_click(GAP)
	_press(KEY_E)
	await _settle()
	var save := FileAccess.get_file_as_string(file_name)
	report.outbound = await _travel(GOAL)
	await _reload(save)
	report.loaded = _state()
	report.repeated = await _travel(GOAL)
	_press(KEY_E)
	await _settle()
	await _right_click(BENCH)
	_click(_screen(SIDE))
	await _settle()
	report.moved = _state()
	await _reload()
	report.moved_load = _state()
	await _right_click(SIDE)
	_click(_screen(BENCH))
	await _settle()
	report.returned = _state()
	await _hover(BENCH)
	_press(KEY_DELETE)
	await _settle()
	report.removed = _state()
	var id: String = report.edits[0][1]
	report.retry = _retry(id)
	await _reload()
	report.removed_load = _state()
	report.retry_load = _retry(id)
	_press(KEY_E)
	await _settle()
	report.direct = await _travel(START)
	_press(KEY_E)
	await _settle()
	_click(_screen(BENCH))
	await _settle()
	report.reused = _state()
	report.stale = _retry(id)
	await _reload()
	report.reused_load = _state()
	await _reroute()
	print("H25 ", JSON.stringify(report))
	quit()
