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
	report.rejected = _playing(pool)
	for i in 2:
		bus.emit_signal(&"module_damaged_3d", "target", "player", 1, 4)
	bus.emit_signal(&"module_damaged_3d", "player", "target", 1, 9)
	report.repeated = _playing(pool)
	bus.emit_signal(&"module_order_action_3d", "guest", "player", "order:A1:served")
	bench.object_id = "workbench"
	bus.emit_signal(&"module_built_3d", bench)
	report.full = _playing(pool)
	await create_timer(0.55).timeout
	report.finished = _playing(pool)
	bus.emit_signal(&"module_built_3d", bench)
	report.reused = _playing(pool)
	await pool.drain()
	print("H36 ", JSON.stringify(report))
	quit()
