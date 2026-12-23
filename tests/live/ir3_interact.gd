extends SceneTree
## Worker observer. Walk using H05 orders, then drive the actual InputMap with E.

var player: CharacterBody3D
var bus: Node
var hud: Label
var owners := []
var sources := []
var grants := []


func _initialize() -> void:
	_run.call_deferred()


func _key(pressed: bool, echo := false) -> void:
	var event := InputEventKey.new()
	event.keycode = KEY_E
	event.physical_keycode = KEY_E
	event.pressed = pressed
	event.echo = echo
	Input.parse_input_event(event)
	Input.flush_buffered_events()


func _press() -> void:
	_key(true)
	await physics_frame
	_key(true, true)
	_key(false)
	await physics_frame


func _walk(direction: Vector3, ticks := 40) -> void:
	for tick in ticks:
		bus.emit_signal(&"module_desired_move_3d", player, &"ai", direction)
		await physics_frame
	await physics_frame
	await physics_frame


func _on_grant(owner_id: String, actor_id: String, action: String, token_id: String, operation_id: String) -> void:
	grants.append([owner_id, actor_id, action, token_id, operation_id])


func _state() -> Dictionary:
	var overlaps := {}
	for area: Area3D in get_nodes_in_group("interactable_3d"):
		if area.overlaps_body(player):
			overlaps[area.get_parent().get_meta("entity_id")] = area.global_position.distance_to(player.global_position)
	return {"hud": hud.text, "overlaps": overlaps, "events": owners.size(), "grants": grants.size()}


func _capture(frame: int) -> void:
	await RenderingServer.frame_post_draw
	var image := root.get_texture().get_image()
	var file := OS.get_cmdline_user_args()[1].path_join("frame-%d.png" % frame)
	if not hud.is_visible_in_tree() or image.save_png(file) != OK:
		push_error("Missing HUD or frame")


func _run() -> void:
	bus = root.get_node("SignalBus")
	var main: String = ProjectSettings.get_setting("application/run/main_scene")
	if change_scene_to_file(main) != OK:
		quit(1)
		return
	while current_scene == null:
		await process_frame
	player = current_scene.get_node(current_scene.get("player_path")) as CharacterBody3D
	hud = current_scene.get_node("HUD/Tokens") as Label
	bus.connect(&"module_interacted", func(id): owners.append(id))
	bus.connect(&"module_token_granted", _on_grant)
	for area: Area3D in get_nodes_in_group("interactable_3d"):
		area.connect(&"module_interacted", func(_id): sources.append(area.get_parent().get_meta("entity_id")))
	await physics_frame
	await physics_frame
	var report := {"scene": current_scene.scene_file_path, "actor": player.get_meta("entity_id")}
	await _press()
	report.far = _state()
	# At z = 1.8 the capsule overlaps, but the origin is outside the configured reach.
	await _walk(Vector3.FORWARD, 28)
	await _press()
	report.edge = _state()
	await _walk(Vector3.FORWARD, 12)
	report.before = _state()
	await _capture(1)
	await _press()
	report.after = _state()
	await _capture(180)
	await _press()
	report.repeat = _state()
	await _walk(Vector3.BACK)
	report.exited = _state()
	await _walk(Vector3.FORWARD)
	await _press()
	report.reentry = _state()
	report.owners = owners
	report.sources = sources
	report.grants = grants
	print("H06 ", JSON.stringify(report))
	quit()
