extends SceneTree
## Worker only. E, R and viewport mouse events drive the installed room.
var bus: Node
var world: Node
var player: CharacterBody3D
var trace := {"rejections": {}, "commits": [], "zones": [], "receipts": []}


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


func _screen(point: Vector3) -> Vector2:
	return root.get_camera_3d().unproject_position(player.get_parent().to_global(point))


func _hover(point: Vector3) -> void:
	var motion := InputEventMouseMotion.new()
	motion.position = _screen(point)
	_send(motion)
	await _settle()


func _click(point: Vector2, double := false) -> void:
	for down in [true, false]:
		var event := InputEventMouseButton.new()
		event.position = point
		event.button_index = MOUSE_BUTTON_LEFT
		event.pressed = down
		event.double_click = double and down
		_send(event)


func _settle() -> void:
	await physics_frame
	await physics_frame


func _load_room() -> void:
	if change_scene_to_file(ProjectSettings.get_setting("application/run/main_scene")) != OK:
		quit(1)
		return
	while current_scene == null:
		await process_frame
	await _settle()
	player = current_scene.view_for("player")


func _capture(frame: int) -> void:
	await RenderingServer.frame_post_draw
	var path := OS.get_cmdline_user_args()[1].path_join("frame-%d.png" % frame)
	if root.get_texture().get_image().save_png(path) != OK:
		push_error("Missing workbench capture")


func _wallet() -> int:
	return world.serialize().entities.player.inventory.coins


func _pose(node: Node3D) -> Array:
	var local: Transform3D = player.get_parent().global_transform.affine_inverse() * node.global_transform
	return [snappedf(local.origin.x, 0.01), snappedf(local.origin.y, 0.01), snappedf(local.origin.z, 0.01),
		roundi(rad_to_deg(local.basis.get_euler().y))]


func _preview() -> Dictionary:
	var ghost := current_scene.get_node("HUD/Selection/Preview") as Node3D
	var panel := current_scene.get_node("HUD/Build") as Label
	return {"pose": _pose(ghost), "visible": ghost.is_visible_in_tree() and panel.is_visible_in_tree(),
		"meshes": ghost.get_child_count(), "text": panel.text, "coins": _wallet()}


func _snapshot() -> Dictionary:
	var state: Dictionary = world.serialize()
	var bodies := []
	for child in player.get_parent().get_children():
		if not child.has_meta("instance_id"):
			continue
		var shape := child.get_child(0) as CollisionShape3D
		var ray := PhysicsRayQueryParameters3D.create(child.global_position + Vector3.UP * 2, child.global_position)
		var hit := player.get_world_3d().direct_space_state.intersect_ray(ray)
		bodies.append({"id": child.get_meta("instance_id"), "pose": _pose(child), "solid": hit.get("collider") == child,
			"box": shape.shape.size == Vector3(2, 1, 1), "meshes": child.get_child_count() - 1})
	return {"bodies": bodies, "coins": _wallet(), "journal": state.applied_operations,
		"same": state.applied_operations == state.placements, "zone": state.zone_snapshot.zone_id}


func _committed(record: Dictionary) -> void:
	var retry := {}
	# Retry at another free site inside the synchronous notification.
	bus.emit_signal(&"module_build_3d", Vector3(-2, 0, 2.5), 0, true, retry)
	trace.commits.append([record.instance_id, _wallet(), world.serialize().placements.size(), retry.reason])


func _receipt(_point: Vector3, _turn: int, commit: bool, result: Dictionary) -> void:
	# Record every evaluated click separately from hover and the rejected reentrant request.
	if commit and result.has("center"):
		trace.receipts.append([result.reason, _wallet()])


func _reject(label: String, point: Vector3) -> void:
	var before := var_to_bytes(world.serialize())
	_click(_screen(point))
	await _settle()
	var sample := _preview()
	sample.unchanged = before == var_to_bytes(world.serialize())
	sample.count = _snapshot().bodies.size()
	trace.rejections[label] = sample


func _door(id: String) -> void:
	var source := player.get_parent()
	var door := current_scene.view_for(id) as Area3D
	for tick in 90:
		if door.overlaps_body(player):
			break
		var stick := player.global_position.direction_to(door.global_position)
		bus.emit_signal(&"module_desired_move_3d", player, &"ai", stick)
		await physics_frame
	_press(KEY_E)
	for tick in 60:
		await physics_frame
		if player.get_parent() != source:
			break
	await _settle()
	trace.zones.append(player.get_parent().get_meta("zone_id"))


func _run() -> void:
	bus = root.get_node("SignalBus")
	world = root.get_node("WorldState")
	await _load_room()
	trace.scene = current_scene.scene_file_path
	trace.display = DisplayServer.get_name()
	trace.yaw = roundi(player.get_parent().rotation_degrees.y)
	bus.connect(&"module_built_3d", _committed)
	var first := Vector3(2.31, 0, -2.14)
	var second := Vector3(-2.16, 0, 2.62)
	var inactive := {}
	bus.emit_signal(&"module_build_3d", first, 1, true, inactive)
	trace.walk = [inactive.reason, _wallet()]
	_press(KEY_E)
	bus.connect(&"module_build_3d", _receipt)
	await _hover(first)
	trace.initial = _preview()
	_press(KEY_R)
	await _settle()
	trace.rotated = _preview()
	await _capture(1)
	_click(_screen(first))
	_click(_screen(first), true)
	await _settle()
	# A second physical double-click event may arrive in the next frame over another cell.
	_click(_screen(second), true)
	await _settle()
	trace.once = _snapshot()
	await _reject("same", first)
	await _reject("partial", Vector3(2.7, 0, -1.1))
	await _reject("wall", Vector3(4.98, 0, -1.6))
	await _reject("outside", Vector3(6, 0, 0))
	await _reject("crate", Vector3(-3.2, 0, 0.12))
	await _reject("door", Vector3(3.1, 0, 0.12))
	await _reject("player", Vector3(0.1, 0, 0.1))
	# Keep the center supported but withdraw the floor under two feet after a green preview.
	var test := Vector3(2.4, 0, 2.12)
	await _hover(test)
	trace.support_before = _preview()
	var floor_shape := player.get_parent().get_node("Floor/Collision") as CollisionShape3D
	floor_shape.position.x -= 2.25
	await _reject("support", test)
	floor_shape.position.x += 2.25
	await _settle()
	var panel := current_scene.get_node("HUD/Build") as Label
	_click(panel.get_global_rect().get_center())
	await _settle()
	trace.hud = [_wallet(), _preview().visible]
	_click(_screen(second))
	_press(KEY_ESCAPE)
	_press(KEY_ESCAPE)
	await _settle()
	trace.cancelled = _wallet()
	for turn in 3:
		_press(KEY_R)
	await _hover(second)
	trace.second = _preview()
	_click(_screen(second))
	await _settle()
	trace.twice = _snapshot()
	await _reject("funds", test)
	_press(KEY_E)
	await _settle()
	trace.exit = [panel.visible, current_scene.get_node("HUD/Inventory").text]
	await _capture(2)
	await _door("door")
	trace.away = _snapshot()
	await _door("return_gate")
	trace.returned = _snapshot()
	# Recreate the autoload and room from the worker's native user:// save.
	var script: Script = world.get_script()
	unload_current_scene()
	world.free()
	var machine := root.get_node("StateMachine")
	machine.change_state(machine.GameState.MENU)
	world = script.new()
	world.name = "WorldState"
	root.add_child(world)
	await _load_room()
	trace.loaded = _snapshot()
	print("H24 ", JSON.stringify(trace))
	quit()
