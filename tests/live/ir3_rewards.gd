extends SceneTree
## Worker-only observer. H16 walks the player. E, doors and Space go through H08.
var bus: Node
var world: Node
var player: CharacterBody3D
var report := {"loads": [], "views": [], "targets": [], "trades": [], "hits": [], "unchanged": {}}


func _initialize() -> void:
	_run.call_deferred()


func _press(code: Key) -> void:
	for down in [true, false]:
		var event := InputEventKey.new()
		event.keycode = code
		event.physical_keycode = code
		event.pressed = down
		Input.parse_input_event(event)
		Input.flush_buffered_events()


func _walk(point: Vector3) -> void:
	bus.emit_signal(&"module_navigate_3d", player, point)
	for tick in 200:
		await physics_frame
		if player.global_position.distance_to(point) <= 0.1:
			await physics_frame
			await physics_frame
			return
	push_error("Player stopped at %s before %s" % [player.global_position, point])


func _door(out: bool) -> void:
	await _walk(Vector3(3 if out else -3, 0, 0))
	var count: int = report.loads.size()
	_press(KEY_E)
	for tick in 60:
		await physics_frame
		if report.loads.size() > count:
			if out:
				var wolf: Node3D = current_scene.view_for("wolf")
				report.views.append([wolf.get_instance_id(), wolf.is_visible_in_tree(), wolf.get_node("Collision").disabled])
			return
	push_error("Door timeout")


func _sample() -> Dictionary:
	var state: Dictionary = world.serialize()
	var hud := current_scene.get_node("HUD/Inventory") as Label
	return {
		"zone": state.zone_snapshot.zone_id, "order": state.order.status,
		"items": state.entities.player.inventory, "damage": state.entities.player.combat.melee.damage,
		"enemy_hp": state.entities.wolf.health, "journal": state.applied_operations.keys(),
		"hud": hud.text if hud.is_visible_in_tree() else "",
	}


func _capture(frame: int) -> void:
	await RenderingServer.frame_post_draw
	var path := OS.get_cmdline_user_args()[1].path_join("frame-%d.png" % frame)
	if root.get_texture().get_image().save_png(path) != OK:
		push_error("Missing HUD frame")


func _reject(name: String) -> void:
	var before := var_to_bytes(world.serialize())
	_press(KEY_E)
	report.unchanged[name] = before == var_to_bytes(world.serialize())


func _replay(name: String) -> void:
	var before := var_to_bytes(world.serialize())
	bus.emit_signal(&"module_defeated_3d", "wolf", "player", "defeat:wolf")
	report.unchanged[name] = before == var_to_bytes(world.serialize())


func _defeated(target: String, actor: String, op: String) -> void:
	if report.has("defeat"):
		return
	report.defeat = [target, actor, op, _sample()]
	_replay("callback")


func _trade(owner: String, actor: String, op: String) -> void:
	var state: Dictionary = world.serialize()
	report.trades.append([owner, actor, op, state.entities.player.combat.melee.damage, state.entities.player.inventory])
	var retry := "exchange:%s:2" % owner
	report.unchanged[owner] = not world.apply_exchange(retry, owner, actor, 1) and var_to_bytes(state) == var_to_bytes(world.serialize())


func _run() -> void:
	bus = root.get_node("SignalBus")
	world = root.get_node("WorldState")
	bus.connect(&"module_level_loaded", func(id): report.loads.append(id))
	bus.connect(&"module_interact_target_3d", func(id, _actor): report.targets.append(id))
	bus.connect(&"module_exchanged_3d", _trade)
	bus.connect(&"module_damaged_3d", func(id, actor, amount, hp): report.hits.append([id, actor, amount, hp]))
	if change_scene_to_file(ProjectSettings.get_setting("application/run/main_scene")) != OK:
		quit(1)
		return
	while current_scene == null:
		await process_frame
	await physics_frame
	player = current_scene.view_for("player")
	report.scene = current_scene.scene_file_path
	report.display = DisplayServer.get_name()
	report.hz = Engine.physics_ticks_per_second
	report.speed = Engine.time_scale
	_replay("forged")
	bus.connect(&"module_defeated_3d", _defeated)
	await _walk(Vector3(0, 0, 1.3))
	_reject("poor")
	report.poor = _sample()
	await _capture(1)
	# Approach from the south. The worker needs the east side of the counter.
	await _walk(Vector3(-3, 0, 1.3))
	_press(KEY_E)
	await _walk(Vector3(0, 0, 1.3))
	await _walk(Vector3(0, 0, -1.3))
	for tick in 240:
		await physics_frame
		if world.serialize().order.status == "ready":
			break
	report.ready = _sample()
	_press(KEY_E)
	_reject("served")
	report.paid = _sample()
	await _walk(Vector3(-1.8, 0, -2.5))
	_reject("locked")
	report.locked = _sample()
	await _walk(Vector3(0, 0, -1.3))
	await _walk(Vector3(0, 0, 1.3))
	_press(KEY_E)
	_reject("rebuy")
	report.armed = _sample()
	await _door(true)
	for tick in 120:
		await physics_frame
		if not report.hits.is_empty():
			break
	_press(KEY_SPACE)
	report.won = _sample()
	await _door(false)
	report.open = _sample()
	await _capture(1800)
	await _walk(Vector3(-1.8, 0, -2.5))
	_press(KEY_E)
	_reject("repeat_sale")
	report.sale = _sample()
	for n in 2:
		await _door(true)
		_press(KEY_SPACE)
		_replay("reload%d" % n)
		await _door(false)
	# The cheaper blade is affordable again. The same shop must still be spent.
	await _walk(Vector3(0, 0, 1.3))
	_reject("after_reload")
	report.end = _sample()
	report.operations = world.serialize().applied_operations
	print("H18 ", JSON.stringify(report))
	quit()
