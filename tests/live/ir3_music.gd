extends SceneTree
## Worker only. Exercise a rejected switch and reverse a fade while both players are live.
var bus: Node
var mixer: Button


func _initialize() -> void:
	_run.call_deferred()


func _request(target: String, trigger := "switch", action := "interact") -> Dictionary:
	var result := {}
	bus.emit_signal(&"module_request_mode_3d", target, trigger, action, result)
	return result


func _gains() -> Array:
	var result := []
	for voice: AudioStreamPlayer in mixer.get_children():
		result.append(db_to_linear(voice.volume_db))
	return result


func _run() -> void:
	bus = root.get_node("SignalBus")
	if change_scene_to_file(ProjectSettings.get_setting("application/run/main_scene")) != OK:
		quit(1)
		return
	while current_scene == null:
		await process_frame
	mixer = current_scene.get_node("HUD/ModeMusic")
	mixer.call("_start")
	var pair := mixer.get_children()
	var report := {"initial": _gains(), "switches": 0}
	report.rejected = _request("unavailable", "console", "inspect")
	await create_timer(0.15).timeout
	report.after_rejection = _gains()
	var before := var_to_bytes(root.get_node("WorldState").serialize())
	var streams := []
	for voice: AudioStreamPlayer in pair:
		streams.append(voice.get_stream_playback())
	for i in 20:
		var old := _gains()
		var result := _request("direct" if i % 2 == 0 else "overview")
		if result.ok and old == _gains():
			report.switches += 1
		await create_timer(0.32 if i == 0 else 0.06).timeout
		if i == 0:
			report.rising = _gains()
		if i == 1:
			report.falling = _gains()
	await create_timer(1.0).timeout
	report.final = _gains()
	report.unchanged = before == var_to_bytes(root.get_node("WorldState").serialize())
	report.same_pair = current_scene.find_children("*", "AudioStreamPlayer", true, false) == pair
	report.voices = []
	for i in pair.size():
		var voice: AudioStreamPlayer = pair[i]
		report.voices.append([voice.bus, voice.playing, voice.get_stream_playback() == streams[i]])
		voice.stop()
	streams.clear()
	await create_timer(0.25).timeout
	print("H37 ", JSON.stringify(report))
	quit()
