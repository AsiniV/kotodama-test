extends SceneTree
## Worker-only mixer stress test. The browser test drives real gameplay separately.


func _initialize() -> void:
	_run.call_deferred()


func _playing(pool: Node) -> Array:
	var clips := []
	for voice: AudioStreamPlayer in pool.get_children():
		if voice.playing:
			clips.append([voice.stream.resource_path.get_file(), voice.volume_db])
	return clips


func _cue(bus: Node, serial: int, action: String, source: String, target: String) -> void:
	var receipt := {"serial": serial, "operation_id": "stress:%d" % serial, "action": action,
		"source": source, "target": target, "quantity": 1}
	receipt.make_read_only()
	bus.emit_signal(&"module_operation_committed_3d", receipt)


func _run() -> void:
	if change_scene_to_file(ProjectSettings.get_setting("application/run/main_scene")) != OK:
		quit(1)
		return
	while current_scene == null:
		await process_frame
	var bus := root.get_node("SignalBus")
	var pool := current_scene.get_node("ActionSFX")
	var report := {"voices": pool.get_child_count()}
	var bench := {"zone_id": "cafe", "actor_id": "player", "object_id": "workbench", "action": "move_build"}
	bus.emit_signal(&"module_order_action_3d", "bar", "player", "order:A1:served")
	bus.emit_signal(&"module_order_action_3d", "guest", "player", "order:A1:cooking")
	bus.emit_signal(&"module_damaged_3d", "target", "guest", 1, 4)
	bus.emit_signal(&"module_damaged_3d", "target", "player", 0, 5)
	bus.emit_signal(&"module_built_3d", bench)
	bench.action = "build"
	bench.object_id = "other"
	bus.emit_signal(&"module_built_3d", bench)
	bus.emit_signal(&"module_order_action_3d", "guest", "player", "order:A1:served")
	_cue(bus, 1, "served", "bar", "player")
	_cue(bus, 2, "damage", "guest", "player")
	_cue(bus, 3, "build", "other", "bench")
	report.rejected = _playing(pool)
	for i in 2:
		_cue(bus, 4 + i, "damage", "player", "target")
	_cue(bus, 6, "damage", "target", "player")
	report.repeated = _playing(pool)
	_cue(bus, 7, "served", "guest", "player")
	_cue(bus, 8, "build", "workbench", "bench")
	report.full = _playing(pool)
	await create_timer(0.55).timeout
	report.finished = _playing(pool)
	_cue(bus, 7, "served", "guest", "player") # Delayed duplicate, past the 80 ms limit.
	_cue(bus, 9, "build", "workbench", "bench")
	report.reused = _playing(pool)
	await pool.drain()
	print("H36 ", JSON.stringify(report))
	quit()
