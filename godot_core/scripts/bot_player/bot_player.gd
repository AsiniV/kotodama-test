extends SceneTree
## Playtest entry point. User arguments are the scenario file and artifact directory.

var player: Node2D
var route: Array[Polygon2D] = []
var rooms_visited: Array[String] = []
var items_collected := 0
var npcs_interacted := 0
var dialogues_opened := 0
var quests_started := 0
var quests_completed := 0
var player_deaths := 0


func _initialize() -> void:
	_run.call_deferred()


func _run() -> void:
	var args := OS.get_cmdline_user_args()
	if args.size() != 2:
		push_error("BotPlayer requires a scenario and an artifact directory")
		quit(1)
		return
	var scenario: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(args[0]))
	var main_scene: String = ProjectSettings.get_setting("application/run/main_scene", "")
	if main_scene.is_empty() or change_scene_to_file(main_scene) != OK:
		push_error("BotPlayer could not load main scene: " + main_scene)
		quit(1)
		return
	while current_scene == null:
		await process_frame
	await physics_frame
	player = _find_player()
	if player == null:
		push_error("BotPlayer found no player in " + main_scene)
		quit(1)
		return

	if not _load_route(scenario.get("room_route", [])):
		quit(1)
		return

	var bus := root.get_node_or_null("SignalBus")
	if bus != null:
		if bus.has_signal("module_dialogue_started"):
			bus.connect("module_dialogue_started", func(_id, _npc): dialogues_opened += 1)
		if bus.has_signal("module_quest_started"):
			bus.connect("module_quest_started", func(_id): quests_started += 1)
		if bus.has_signal("module_quest_completed"):
			bus.connect("module_quest_completed", func(_id, _rewards): quests_completed += 1)
		if bus.has_signal("module_died"):
			bus.connect("module_died", func(actor): player_deaths += int(actor == player))

	var result := {
		"scene": current_scene.scene_file_path, "actions_executed": [],
		"has_items": not _targets("item").is_empty(),
		"has_dialogues": not _targets("npc").is_empty(),
		"has_quests": current_scene.find_child("QuestRuntime", true, false) != null,
	}
	var start := current_scene.find_child("StartPoint", true, false) as Node2D
	var end := current_scene.find_child("EndPoint", true, false) as Node2D
	result.has_start_point = start != null
	result.has_end_point = end != null
	result.has_line_of_sight = false
	if start and end:
		var ray := PhysicsRayQueryParameters2D.create(start.global_position, end.global_position)
		result.has_line_of_sight = start.get_world_2d().direct_space_state.intersect_ray(ray).is_empty()

	var initial_position := player.global_position
	var initial_view_center := _view_center()
	var last_position := initial_position
	var moving := false
	var stuck_frames := 0
	var step := 0
	var elapsed := 0
	var slowest_frame := 1
	var frames := int(scenario.max_frames)
	var can_capture := DisplayServer.get_name() != "headless"
	if not can_capture:
		print("BotPlayer: screenshots unavailable with the headless display driver")
	for frame in range(1, frames + 1):
		var tick := Time.get_ticks_usec()
		while step < scenario.steps.size() and int(scenario.steps[step].frame) == frame:
			var action: String = scenario.steps[step].action
			if moving:
				_stop_move()
			moving = action == "move" and InputMap.has_action("move_right")
			_act(action)
			result.actions_executed.append(action)
			step += 1
		if moving and not route.is_empty():
			_follow_route()
			moving = rooms_visited.size() < route.size()
		await process_frame
		if not is_instance_valid(player):
			push_error("BotPlayer lost the player at frame %d" % frame)
			quit(1)
			return
		if moving and last_position.is_equal_approx(player.global_position):
			stuck_frames += 1
		last_position = player.global_position
		var duration := maxi(1, Time.get_ticks_usec() - tick)
		elapsed += duration
		slowest_frame = maxi(slowest_frame, duration)
		if can_capture and (frame == 1 or frame == frames):
			await RenderingServer.frame_post_draw
			var image := root.get_texture().get_image()
			var png := args[1].path_join("frame-%d.png" % frame)
			# Publish only complete PNGs if the process is stopped mid-write.
			if image == null or image.save_png(png + ".part") != OK or DirAccess.rename_absolute(png + ".part", png) != OK:
				push_error("BotPlayer failed to capture frame %d" % frame)
				quit(1)
				return
	if moving:
		_stop_move()
	result.merge({
		"frames_rendered": frames, "fps_avg": 1000000.0 * frames / elapsed,
		"fps_min": 1000000.0 / slowest_frame,
		"player_displacement": initial_position.distance_to(player.global_position),
		"camera_displacement": initial_view_center.distance_to(_view_center()),
		"items_collected": items_collected, "npcs_interacted": npcs_interacted,
		"dialogues_opened": dialogues_opened, "quests_started": quests_started,
		"quests_completed": quests_completed, "player_deaths": player_deaths,
		"stuck_frames": stuck_frames, "rooms_visited": rooms_visited,
		"reached_end_point": not route.is_empty() and rooms_visited.size() == route.size(),
	})
	print("BotPlayer:report " + JSON.stringify(result))
	if current_scene.has_node("AudioMap"):
		# Let the audio mixer release active streams before the headless driver exits.
		unload_current_scene()
		await create_timer(0.1).timeout
	quit()


func _view_center() -> Vector2:
	return root.canvas_transform.affine_inverse() * root.get_visible_rect().get_center()


# Resolve checkpoints against the polygons in the running, integrated level.
func _load_route(ids: Array) -> bool:
	if ids.is_empty():
		return true
	var rooms := {}
	for room in current_scene.find_children("*", "Polygon2D", true, false):
		if room.has_meta("room_id"):
			rooms[room.get_meta("room_id")] = room
	for id in ids:
		if not rooms.has(id):
			push_error("BotPlayer could not find room " + str(id))
			return false
		route.append(rooms[id])
	if not _inside_room(route[0]):
		push_error("BotPlayer did not spawn in the route's start room")
		return false
	return true


func _inside_room(room: Polygon2D) -> bool:
	return Geometry2D.is_point_in_polygon(room.to_local(player.global_position), room.polygon)


func _follow_route() -> void:
	if rooms_visited.size() == route.size():
		return
	var room := route[rooms_visited.size()]
	if _inside_room(room):
		rooms_visited.append(str(room.get_meta("room_id")))
		_stop_move()
		return
	# Integrated rooms are rectangles. Steer toward the center using gameplay input.
	var center := (room.polygon[0] + room.polygon[2]) * 0.5
	var direction := player.global_position.direction_to(room.to_global(center))
	Input.action_press("move_right", maxf(0.0, direction.x))
	Input.action_press("move_left", maxf(0.0, -direction.x))
	Input.action_press("move_down", maxf(0.0, direction.y))
	Input.action_press("move_up", maxf(0.0, -direction.y))


func _stop_move() -> void:
	Input.action_release("move_right")
	if not route.is_empty():
		for action in ["move_left", "move_down", "move_up"]:
			Input.action_release(action)


func _find_player() -> Node2D:
	var players := get_nodes_in_group("player")
	for actor in players:
		if actor is CharacterBody2D:
			return actor
	for actor in players:
		if actor is Node2D:
			return actor
	for player_name in ["Player", "player", "Character", "character", "Hero", "hero"]:
		var named := current_scene.find_child(player_name, true, false) as Node2D
		if named:
			return named
	return null


func _targets(kind: String) -> Array[Node]:
	var targets := get_nodes_in_group(kind)
	for node in current_scene.find_children("*", "Node2D", true, false):
		if node.get_meta("entity_type", "") == kind and node not in targets:
			targets.append(node)
	return targets


func _nearest(kind: String) -> Node2D:
	var nearest: Node2D
	var closest := INF
	for node in _targets(kind):
		if node is Node2D:
			var distance := player.global_position.distance_squared_to(node.global_position)
			if distance < closest:
				closest = distance
				nearest = node
	return nearest


func _act(action: String) -> void:
	match action:
		"move":
			if route.is_empty() and InputMap.has_action("move_right"):
				Input.action_press("move_right")
		"interact", "talk":
			var target := _nearest("npc" if action == "talk" else "interactable")
			if not target:
				return
			if action == "talk" and target.has_method("talk"):
				target.call("talk", player)
				npcs_interacted += 1
			elif target.has_method("interact"):
				var interacted: Variant = target.call("interact")
				if interacted is bool and not interacted:
					return
				if action == "talk" or target.get_parent().get_meta("entity_type", "") == "npc":
					npcs_interacted += 1
		"attack":
			var target := _nearest("enemy")
			if target and player.has_method("attack"):
				player.call("attack", target)
		"collect":
			var target := _nearest("item")
			if target:
				for method in ["collect", "pick_up"]:
					if target.has_method(method):
						var collected: Variant = target.call(method)
						if not (collected is bool and not collected):
							items_collected += 1
						break
