extends SceneTree
## Drive the configured main scene using input. Only observe its nodes and signals.

var events: Array[String] = []


func _initialize() -> void:
	_run.call_deferred()


func _run() -> void:
	var main: String = ProjectSettings.get_setting("application/run/main_scene")
	assert(main == "res://scenes/levels/main_level.tscn")
	var status := change_scene_to_file(main)
	assert(status == OK)
	while current_scene == null:
		await process_frame
	for i in 5:
		await physics_frame
	var player := current_scene.get_node("World/Player") as CharacterBody2D
	var audio := current_scene.get_node("AudioMap")
	var tracks := {}
	for track: AudioStreamPlayer in audio.get_node("Tracks").get_children():
		tracks[track.get_meta("audio_id")] = track
	var grove: AudioStreamPlayer = tracks.grove
	var tower: AudioStreamPlayer = tracks.tower
	var chime: AudioStreamPlayer = tracks.chime
	assert(grove.stream.resource_path == "res://assets/music/grove.ogg")
	assert(tower.stream.resource_path == "res://assets/music/tower.ogg")
	assert(chime.stream.resource_path == "res://assets/audio/chime.wav")
	assert(player.global_position == Vector2(2368, 1632))
	assert(audio.get_node("Zones/Zone0").overlaps_body(player))
	assert(grove.playing and not tower.playing and not chime.playing)
	root.get_node("SignalBus").connect(&"module_interacted", func(id): events.append(id))
	var playback := grove.get_stream_playback()
	var start := grove.get_playback_position()
	for i in 20:
		await physics_frame
		assert(grove.get_stream_playback() == playback and not chime.playing)
	var key := InputEventKey.new()
	key.physical_keycode = KEY_E
	key.pressed = true
	Input.parse_input_event(key)
	await physics_frame
	key = key.duplicate()
	key.pressed = false
	Input.parse_input_event(key)
	await physics_frame
	assert(events == ["bell"] and chime.playing)
	assert(grove.get_stream_playback() == playback and grove.get_playback_position() > start)
	print("player=", player.global_position, " ", grove.stream.resource_path, " playing=", grove.playing,
			" same playback 20 frames ", start, " -> ", grove.get_playback_position())
	print("E -> module_interacted ", events, " ", chime.stream.resource_path, " playing=", chime.playing)

	await create_timer(1.0).timeout
	assert(not chime.playing)
	Input.action_press("move_right")
	while not tower.playing:
		assert(grove.get_stream_playback() == playback and not chime.playing)
		await physics_frame
	assert(audio.get_node("Zones/Zone1").overlaps_body(player))
	playback = tower.get_stream_playback()
	while player.global_position.x < 2656:
		assert(tower.get_stream_playback() == playback and not grove.playing and not chime.playing)
		await physics_frame
	Input.action_release("move_right")
	assert(audio.get_node("Zones/Zone1").overlaps_body(player))
	assert(tower.playing and not grove.playing and not chime.playing)
	start = tower.get_playback_position()
	for i in 30:
		await physics_frame
		assert(tower.get_stream_playback() == playback and not grove.playing and not chime.playing)
	assert(tower.get_playback_position() > start and events == ["bell"])
	print("player=", player.global_position, " ", tower.stream.resource_path, " playing=", tower.playing,
			" same playback 30 frames ", start, " -> ", tower.get_playback_position())
	Input.action_press("move_right")
	while player.global_position.x < 2848:
		await physics_frame
	Input.action_release("move_right")
	assert(grove.playing and not tower.playing and not chime.playing)
	print("outside zones: ambient restored")
	playback = null
	unload_current_scene()
	await create_timer(0.1).timeout
	quit()
