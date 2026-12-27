extends SceneTree
## Worker-only input replay. Collect raw observations, including failed attempts.
const KEYS := {
	"move_left": KEY_A, "move_right": KEY_D, "move_up": KEY_W, "move_down": KEY_S, "interact": KEY_E,
}

var player: CharacterBody3D
var events := []
var scales := []


func _initialize() -> void:
	_run.call_deferred()


func _key(action: String, down: bool) -> void:
	var event := InputEventKey.new()
	event.keycode = KEYS[action]
	event.physical_keycode = event.keycode
	event.pressed = down
	Input.parse_input_event(event)
	Input.flush_buffered_events()


func _observe(action: String, ticks: int) -> Dictionary:
	var zone := player.get_parent()
	var state: Dictionary = root.get_node("WorldState").serialize()
	var actor: String = player.get_meta("entity_id")
	var areas := []
	for entity in zone.get_children():
		if not entity.has_meta("entity_id"):
			continue
		var area := entity as Area3D
		if area == null:
			area = entity.get_node_or_null("Interactable") as Area3D
		if area != null and area.overlaps_body(player):
			areas.append(entity.get_meta("entity_id"))
	var contacts := []
	for i in player.get_slide_collision_count():
		var body := player.get_slide_collision(i).get_collider() as Node
		if body != null and body.has_meta("entity_id"):
			contacts.append(body.get_meta("entity_id"))
	var camera := root.get_camera_3d()
	var view := ""
	if camera != null:
		if camera.projection == Camera3D.PROJECTION_PERSPECTIVE:
			view = "follow"
		elif is_equal_approx(camera.global_basis.z.y, 1.0 / sqrt(3.0)):
			view = "isometric"
	var hud := current_scene.get_node_or_null("HUD/Tokens") as Label
	var sample := {
		"camera": view, "hud": hud.text if hud != null and hud.is_visible_in_tree() else "",
		"action": action, "ticks": ticks, "actor": actor, "zone": zone.get_meta("zone_id"),
		"state_zone": state.zone_snapshot.zone_id, "position": [player.position.x, player.position.y, player.position.z],
		"areas": areas, "contacts": contacts, "events": events,
		"inventory": state.entities[actor].inventory, "operations": state.applied_operations.keys(),
	}
	events = []
	return sample


func _capture(frame: int) -> void:
	await RenderingServer.frame_post_draw
	var path := OS.get_cmdline_user_args()[1].path_join("frame-%d.png" % frame)
	if root.get_texture().get_image().save_png(path) != OK:
		push_error("Missing 3D route capture")


func _record_scale() -> void:
	if not scales.has(Engine.time_scale):
		scales.append(Engine.time_scale)


func _run() -> void:
	var plan: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(OS.get_cmdline_user_args()[0]))
	var bus := root.get_node("SignalBus")
	bus.connect(&"module_level_loaded", func(id): events.append(["load", id]))
	bus.connect(&"module_interact_target_3d", func(owner, actor): events.append(["target", owner, actor]))
	bus.connect(&"module_token_granted", func(owner, actor, action, token, op):
		events.append(["grant", owner, actor, action, token, op]))
	physics_frame.connect(_record_scale)
	_record_scale()
	if change_scene_to_file(ProjectSettings.get_setting("application/run/main_scene")) != OK:
		quit(1)
		return
	while current_scene == null:
		await process_frame
	await physics_frame
	await physics_frame
	player = get_first_node_in_group("player") as CharacterBody3D
	if player == null:
		push_error("Missing 3D player")
		quit(1)
		return
	bus.connect(&"module_zone_finished_3d", func(source, target, reason):
		events.append(["zone", source, target, reason]))
	await _capture(1)
	await physics_frame
	var samples := [_observe("", 0)]
	var frame := 1
	for step in plan.route:
		var action: String = step.action
		var start := frame
		_key(action, true)
		for tick in int(step.ticks):
			await physics_frame
			frame += 1
		_key(action, false)
		samples.append(_observe(action, frame - start))
	await _capture(frame)
	print("Route3D:report ", JSON.stringify({
		"scene": current_scene.scene_file_path, "display": DisplayServer.get_name(),
		"time_scales": scales, "samples": samples, "trailing_events": events,
	}))
	quit()
