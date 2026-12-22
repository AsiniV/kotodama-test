extends SceneTree
## Worker-only input driver. The scenario contains waypoints, never the scoring rules.

var hero: CharacterBody2D
var entities := {}
var pickups := {}
var events: Array[String] = []
var animations: Array[String] = []
var audio: Array[String] = []
var frames := {}
var previous_audio: Array[String] = []
var deaths := 0
var pressing := false
var visible_hero := false
var travel := 0.0


func _initialize() -> void:
	_run.call_deferred()


func _interacted(id: String) -> void:
	if not entities.has(id):
		return
	var zone: Area2D = entities[id].get_node_or_null("Interaction")
	if not zone or not zone.overlaps_body(hero):
		return
	# A pickup is a one-shot zone. A normal interaction with an item is insufficient.
	if pickups.has(id) and zone.get("_trigger") == "":
		events.append("pickup:" + id)
	elif pressing:
		events.append("interact:" + id)


func _observe(moved: bool, tracks: Array[Node]) -> void:
	var playing: Array[String] = []
	var music := false
	for track in tracks:
		if track.playing and track.stream:
			var key := str(track.bus) + ":" + str(track.stream.resource_path)
			playing.append(key)
			if not audio.has(key):
				audio.append(key)
			if track.bus == &"Music":
				music = true
			if track.bus == &"SFX" and not previous_audio.has(key):
				events.append("sfx")
	previous_audio = playing
	var sprite := hero.get_node_or_null("Sprite")
	if not sprite or not sprite.is_visible_in_tree():
		return
	if sprite is Sprite2D and sprite.texture:
		visible_hero = true
	elif sprite is AnimatedSprite2D and sprite.is_playing() and sprite.sprite_frames:
		var clip := str(sprite.animation)
		if not sprite.sprite_frames.get_frame_texture(clip, sprite.frame):
			return
		visible_hero = true
		if frames.has(clip) and frames[clip] != sprite.frame:
			if not animations.has(clip):
				animations.append(clip)
			if clip == "walk" and moved and music and not events.has("musical_walk"):
				events.append("musical_walk")
		frames[clip] = sprite.frame


func _steer(direction: Vector2) -> void:
	Input.action_press("move_right", maxf(0.0, direction.x))
	Input.action_press("move_left", maxf(0.0, -direction.x))
	Input.action_press("move_down", maxf(0.0, direction.y))
	Input.action_press("move_up", maxf(0.0, -direction.y))


func _interact(down: bool) -> void:
	pressing = down
	var key := InputEventAction.new()
	key.action = &"interact"
	key.pressed = down
	Input.parse_input_event(key)


func _run() -> void:
	var args := OS.get_cmdline_user_args()
	var plan: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(args[0]))
	if change_scene_to_file(ProjectSettings.get_setting("application/run/main_scene")) != OK:
		quit(1)
		return
	while current_scene == null:
		await process_frame
	for node in get_nodes_in_group("player"):
		if node is CharacterBody2D:
			hero = node
			break
	if not hero:
		push_error("Missing controlled player")
		quit(1)
		return
	for node in current_scene.find_children("*", "Node2D", true, false):
		if node.has_meta("entity_id"):
			var id: String = node.get_meta("entity_id")
			entities[id] = node
			var zone := node.get_node_or_null("Interaction")
			if node.get_meta("entity_type") == "item" and zone and zone.get("_trigger") == "pickup":
				pickups[id] = true
	var bus := root.get_node("SignalBus")
	if bus.has_signal("module_interacted"):
		bus.connect("module_interacted", _interacted)
	if bus.has_signal("module_died"):
		bus.connect("module_died", func(actor): deaths += int(actor == hero))
	bus.connect("module_dialogue_started", func(_id, npc):
		if pressing and events.has("interact:" + npc):
			events.append("dialogue:" + npc))
	bus.connect("module_quest_started", func(id):
		var runtime := current_scene.get_node_or_null("QuestRuntime")
		if pressing and runtime and runtime.get_stage_id(id) != "":
			events.append("quest:" + id))

	var start := current_scene.find_child("StartPoint", true, false) as Node2D
	var end := current_scene.find_child("EndPoint", true, false) as Node2D
	var tracks := current_scene.find_children("*", "AudioStreamPlayer", true, false)
	var last := hero.global_position
	var index := 0
	var waiting := 0
	var reached := false
	var missing: Array[String] = []
	var frame := 0
	var limit := int(plan.max_frames)
	while frame < limit:
		await physics_frame
		frame += 1
		var distance := last.distance_to(hero.global_position)
		travel += distance
		last = hero.global_position
		_observe(distance > 0.01, tracks)
		if start and end and start.global_position.distance_to(end.global_position) > 40 and travel > 32:
			if not reached and last.distance_to(end.global_position) <= 12:
				events.append("end")
				reached = true
			if reached and last.distance_to(start.global_position) <= 12 and not events.has("return"):
				events.append("return")
		if frame == 1 or frame == limit or (index == plan.route.size() and waiting >= 30):
			await RenderingServer.frame_post_draw
			var name := "frame-1.png" if frame == 1 else "frame-%d.png" % limit
			if root.get_texture().get_image().save_png(args[1].path_join(name)) != OK:
				quit(1)
				return
			if frame > 1:
				break
		if frame <= 20:
			continue
		if index == plan.route.size():
			waiting += 1
			continue
		var key: String = plan.route[index]
		var marker := key in ["start", "end"]
		var target: Node2D = entities.get(key)
		if marker:
			target = start if key == "start" else end
		if not is_instance_valid(target):
			missing.append(key)
			index += 1
			waiting = 0
			continue
		if last.distance_to(target.global_position) > (10 if marker else 24):
			_steer(last.direction_to(target.global_position))
			waiting = 0
			continue
		_steer(Vector2.ZERO)
		waiting += 1
		if not marker and waiting in [4, 7]:
			_interact(waiting == 4)
		if waiting >= 18:
			index += 1
			waiting = 0
	print("Adventure:report " + JSON.stringify({
		"scene": current_scene.scene_file_path, "frames": frame, "travel": travel,
		"events": events, "deaths": deaths, "animations": animations, "audio": audio,
		"visible_hero": visible_hero, "missing_targets": missing,
		"route_complete": missing.is_empty() and index == plan.route.size(),
	}))
	# The mixer can still own the Vorbis playback after the player leaves
	# the tree. Wait for release without retaining the playback ourselves.
	var pending: Array[WeakRef] = []
	for track in tracks:
		if is_instance_valid(track) and track.playing:
			var playback: AudioStreamPlayback = track.get_stream_playback()
			if playback:
				pending.append(weakref(playback))
			track.stop()
	unload_current_scene()
	var deadline := Time.get_ticks_msec() + 2000
	while pending.any(func(ref): return ref.get_ref() != null):
		if Time.get_ticks_msec() >= deadline:
			push_error("Audio playback still live after scene unload")
			break
		await process_frame
	quit()
