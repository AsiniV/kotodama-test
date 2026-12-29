extends "res://scripts/bot_player/h10.gd"
## H10 owns all movement, key timing, captures and SignalBus observations.
## Sample the physical views and mixer independently of the game's HUD.
var _sounds := []
var _playing := {}
var _clips := {}
var _paths := {}
var _builds := []
var _feedback := []
var _watching := false
var _tracking := false


func _key(action: String, down: bool) -> void:
	if action == "delete":
		var key := InputEventKey.new()
		key.keycode = KEY_DELETE
		key.physical_keycode = KEY_DELETE
		key.pressed = down
		Input.parse_input_event(key)
		Input.flush_buffered_events()
	elif action == "reopen":
		if down:
			# Recreate both the room and the autoload. Only H19's own file survives.
			var old := root.get_node("WorldState")
			var fresh: Node = old.get_script().new()
			fresh.name = old.name
			current_scene.free()
			old.free()
			root.add_child(fresh)
			if change_scene_to_file(ProjectSettings.get_setting("application/run/main_scene")) != OK:
				push_error("Cannot reopen room")
		else:
			player = get_first_node_in_group("player") as CharacterBody3D
	else:
		super(action, down)


func _pointer(step: Dictionary, down: bool) -> void:
	_tracking = step.action == "right"
	var local := step.duplicate()
	for field in ["point", "end"]:
		if local.get(field) != null:
			var p: Array = local[field]
			var world := player.get_parent_node_3d().to_global(Vector3(p[0], 0, p[1]))
			local[field] = [world.x, world.z]
	super(local, down)


func _record_scale() -> void:
	super()
	if current_scene == null or not is_instance_valid(player):
		return
	if _tracking:
		for body in player.get_parent().get_children():
			if body is CharacterBody3D and body.has_meta("entity_id"):
				var id: String = body.get_meta("entity_id")
				if not _paths.has(id):
					_paths[id] = []
				_paths[id].append([body.position.x, body.position.z])
	var pool := current_scene.get_node_or_null("ActionSFX")
	if pool:
		for voice: AudioStreamPlayer in pool.get_children():
			if voice.playing and voice.stream != null and voice.bus == &"SFX":
				var playback := voice.get_stream_playback()
				if playback != null and _playing.get(voice) != playback.get_instance_id():
					_playing[voice] = playback.get_instance_id()
					_sounds.append(voice.stream.resource_path.get_file().get_basename())
	var anim := player.get_node_or_null("Visual/Model/AnimationPlayer") as AnimationPlayer
	if anim != null and anim.is_playing() and player.get_node("Visual").is_visible_in_tree():
		var clip := anim.current_animation
		if not _clips.has(clip):
			_clips[clip] = []
		_clips[clip].append(anim.current_animation_position)


func _observe(action: String, ticks: int) -> Dictionary:
	var bus := root.get_node("SignalBus")
	if not _watching:
		_watching = true
		bus.connect(&"module_build_3d", func(_p, _t, commit, result):
			if commit: _builds.append(result.get("reason", "")))
		bus.connect(&"module_order_3d", func(_ticket, _paused, message):
			if message != "": _feedback.append(message))
		if bus.has_signal(&"module_selection_changed_3d"):
			bus.connect(&"module_selection_changed_3d", func(ids): selected = ids)
			bus.connect(&"module_group_order_changed_3d", func(order): group_status = order.status)
	var sample := super(action, ticks)
	var world := root.get_node("WorldState")
	var state: Dictionary = world.serialize()
	var session := {}
	bus.emit_signal(&"module_session_3d", session)
	var order: Dictionary = state.get("order", {})
	var work := {}
	if order.has("worker_id"):
		bus.emit_signal(&"module_check_work_3d", order.worker_id, work)
	var bodies := {}
	var visible := []
	var solid := {}
	for body in player.get_parent().get_children():
		if body is StaticBody3D and body.has_meta("instance_id") and not body.get_node("Collision").disabled:
			solid[body.get_meta("instance_id")] = [body.position.x, body.position.z]
		if body is Node3D and body.has_meta("entity_id"):
			var id: String = body.get_meta("entity_id")
			bodies[id] = [body.position.x, body.position.z]
			for mesh: MeshInstance3D in body.find_children("*", "MeshInstance3D", true, false):
				if mesh.mesh and mesh.is_visible_in_tree() and root.get_camera_3d().is_position_in_frustum(mesh.global_position):
					visible.append(id)
					break
	var themes := []
	var music := current_scene.get_node_or_null("HUD/ModeMusic")
	if music:
		for voice: AudioStreamPlayer in music.get_children():
			if voice.volume_db > -1 and voice.bus == &"Music":
				themes.append(voice.stream.resource_path.get_file().get_basename())
	print("Hybrid3D ", JSON.stringify({
		"world": state.world_id, "mode": session.mode, "bodies": bodies, "visible": visible,
		"order": order.get("status", ""), "cook": order.get("worker_id", ""),
		"remaining": order.get("remaining_ms", 0), "working": work.get("working", false),
		"selected": Array(selected), "group": group_status, "paths": _paths,
		"solid": solid, "builds": _builds, "feedback": _feedback, "sounds": _sounds,
		"themes": themes, "clips": _clips, "loaded": world._store.status,
	}))
	_tracking = false
	_paths.clear()
	_builds.clear()
	_feedback.clear()
	_sounds.clear()
	_clips.clear()
	return sample
