extends SceneTree
## Worker only. Exercise the generated main scene through real E and movement bindings.
const ACTOR := "player_0"
var bus: Node
var world: Node
var player: CharacterBody3D
var report := {"steps": [], "loads": [], "grants": [], "requests": [], "changes": [], "blind_frames": 0}
var source: Node
var last_draw := 0
var started := 0
var gap := 0
var outcome := {}


func _initialize() -> void:
	_run.call_deferred()


func _key(code: Key, pressed: bool) -> void:
	var event := InputEventKey.new()
	event.keycode = code
	event.physical_keycode = code
	event.pressed = pressed
	Input.parse_input_event(event)
	Input.flush_buffered_events()


func _press() -> void:
	_key(KEY_E, true)
	_key(KEY_E, false)


func _walk(key: Key, ticks: int) -> float:
	var origin := player.position
	_key(key, true)
	for tick in ticks:
		await physics_frame
	_key(key, false)
	await physics_frame
	return player.position.distance_to(origin)


func _request() -> String:
	var result := {}
	bus.emit_signal(&"module_request_mode_3d", "explore", "door", "interact", result)
	return result.reason


func _drawn() -> void:
	var now := Time.get_ticks_usec()
	if started:
		gap = maxi(gap, now - last_draw)
		var camera := root.get_camera_3d()
		if camera == null or not camera.is_position_in_frustum(player.global_position + Vector3.UP):
			report.blind_frames += 1
		if not outcome.is_empty():
			outcome.gap_us = gap
			outcome.first_draw_us = now - started
			started = 0
	last_draw = now


func _changed(previous: String, current: String) -> void:
	# The new view must own the viewport before unloading the source.
	var zone := player.get_parent()
	report.changes.append([previous, current, is_instance_valid(source) and source.is_inside_tree()
		and zone != source and zone.get_node("View/Camera3D") == root.get_camera_3d()
		and world.serialize().zone_snapshot.zone_id == zone.get_meta("zone_id")])


func _finished(old: String, target: String, reason: String) -> void:
	outcome = {"from": old, "to": target, "reason": reason, "duration_us": Time.get_ticks_usec() - started,
		"reentrant": _request()}


func _counts() -> Dictionary:
	var handlers := {}
	for channel in bus.get_signal_list():
		if String(channel.name).begins_with("module_"):
			handlers[channel.name] = bus.get_signal_connection_list(channel.name).size()
	return {"handlers": handlers, "nodes": get_node_count(),
		"orphans": Performance.get_monitor(Performance.OBJECT_ORPHAN_NODE_COUNT)}


func _inspect() -> void:
	var snapshot: Dictionary = world.serialize()
	var zone := player.get_parent()
	var id: String = zone.get_meta("zone_id")
	var camera := root.get_camera_3d()
	var tokens := current_scene.get_node("HUD/Tokens") as Label
	var views := true
	for key: String in snapshot.entities:
		var view: Node3D = current_scene.view_for(key)
		if snapshot.entities[key].zone_id == id:
			views = views and view != null and view.get_parent() == zone and view.get_meta("entity_id") == key
		else:
			views = views and view == null
	var counts := _counts()
	if not report.counts.has(id):
		report.counts[id] = counts
	outcome.merge({
		"zone": id, "actor": snapshot.player_id, "inventory": snapshot.entities[ACTOR].inventory,
		"state_zone": snapshot.zone_snapshot.zone_id, "position": [player.position.x, player.position.y, player.position.z],
		"views": views and current_scene.view_for(ACTOR) == player and get_nodes_in_group("player") == [player],
		"cleanup": counts == report.counts[id] and current_scene.find_children("*", "SubViewport", true, false).is_empty(),
		"floor": player.is_on_floor(), "camera": current_scene.find_children("*", "Camera3D", true, false) == [camera]
			and camera == zone.get_node("View/Camera3D") and camera.is_current(),
		"projection": camera.projection, "hud": tokens.text, "visible": tokens.is_visible_in_tree(),
		"mode_ui": current_scene.get_node("HUD/Mode").text,
	})
	report.steps.append(outcome)


func _cross() -> void:
	# Include the frame straddling the keypress and the first draw after the operation.
	await RenderingServer.frame_post_draw
	await physics_frame
	source = player.get_parent()
	var before := var_to_bytes(world.serialize())
	var previous := root.get_camera_3d()
	var transform := previous.global_transform
	var origin := player.transform
	outcome = {}
	gap = 0
	_key(KEY_W, true)
	started = Time.get_ticks_usec()
	_press()
	_press()
	var duplicate := _request()
	for frame in 120:
		await process_frame
		if not started:
			break
	if started:
		push_error("No zone result after double E")
		quit(1)
		return
	await physics_frame
	await physics_frame
	_key(KEY_W, false)
	outcome.duplicate = duplicate
	if outcome.reason == "ok":
		outcome.released = not is_instance_valid(source) and not is_instance_valid(previous)
	else:
		outcome.rollback = before == var_to_bytes(world.serialize()) and player.get_parent() == source \
			and player.transform.is_equal_approx(origin) and root.get_camera_3d() == previous \
			and previous.global_transform.is_equal_approx(transform)
	_inspect()


func _capture(frame: int) -> void:
	await RenderingServer.frame_post_draw
	var path := OS.get_cmdline_user_args()[1].path_join("frame-%d.png" % frame)
	if root.get_texture().get_image().save_png(path) != OK:
		push_error("Missing door capture")


func _run() -> void:
	var scenario: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(OS.get_cmdline_user_args()[0]))
	bus = root.get_node("SignalBus")
	world = root.get_node("WorldState")
	bus.connect(&"module_level_loaded", func(id): report.loads.append(id))
	bus.connect(&"module_token_granted", func(owner, actor, action, token, op): report.grants.append([owner, actor, action, token, op]))
	bus.connect(&"module_interact_target_3d", func(owner, actor): report.requests.append([owner, actor]))
	var main: String = ProjectSettings.get_setting("application/run/main_scene")
	if change_scene_to_file(main) != OK:
		quit(1)
		return
	while current_scene == null:
		await process_frame
	await physics_frame
	await physics_frame
	player = current_scene.view_for(ACTOR)
	bus.connect(&"module_zone_finished_3d", _finished)
	bus.connect(&"module_mode_changed_3d", _changed)
	RenderingServer.frame_post_draw.connect(_drawn)
	report.scene = current_scene.scene_file_path
	report.counts = {"cafe": _counts()}
	report.locked = _request()
	_press()
	report.far = _request()
	for cycle in int(scenario.cycles):
		await _walk(KEY_D, 25)
		if scenario.cycles == 1:
			await _capture(1)
		await _cross()
		if outcome.reason != "ok":
			await _capture(20)
			report.recovered_walk = await _walk(KEY_A, 2)
			break
		if cycle == 0:
			await _capture(1)
		outcome.walk = await _walk(KEY_D, 2)
		await _cross()
		_press()
		await physics_frame
	if scenario.cycles == 10:
		await _capture(20)
	report.final = world.serialize()
	print("H09 ", JSON.stringify(report))
	quit()
