extends SceneTree
## Worker-only input replay. Collect raw observations, including failed attempts.
const KEYS := {
	"move_left": KEY_A, "move_right": KEY_D, "move_up": KEY_W, "move_down": KEY_S, "interact": KEY_E, "attack": KEY_SPACE,
}

var player: CharacterBody3D
var events := []
var scales := []
var selected := PackedStringArray()
var group_status := ""
var models := {}
var _clip_start := {}
var _advanced := PackedStringArray()


func _initialize() -> void:
	_run.call_deferred()


func _key(action: String, down: bool) -> void:
	var event := InputEventKey.new()
	event.keycode = KEYS[action]
	event.physical_keycode = event.keycode
	event.pressed = down
	Input.parse_input_event(event)
	Input.flush_buffered_events()


func _pointer(step: Dictionary, down: bool) -> void:
	var point: Array = step.end if step.action == "drag" and not down else step.point
	var event := InputEventMouseButton.new()
	event.position = root.get_camera_3d().unproject_position(Vector3(point[0], 0, point[1]))
	event.button_index = MOUSE_BUTTON_RIGHT if step.action == "right" else MOUSE_BUTTON_LEFT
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
		# Keep the original imported instance and physical owner across reparenting.
		if player.has_node("Grip") and entity != player and entity is PhysicsBody3D \
				and not models.has(entity) and entity.has_node("Visual"):
			models[entity] = entity.get_node("Visual")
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
		elif is_equal_approx(camera.global_basis.z.y, 1.0):
			view = "rts"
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
	if player.has_node("Grip"):
		sample.flags = state.flags.duplicate()
		sample.models = {}
		for body in models.keys():
			if not is_instance_valid(body):
				models.erase(body)
				continue
			var visual: Node3D = models[body]
			if visual.get_child_count() != 1 or visual.get_parent() not in [body, player.get_node("Grip")]:
				continue
			sample.models[body.get_meta("entity_id")] = {
				"glb": visual.get_child(0).scene_file_path, "visible": visual.is_visible_in_tree(),
				"carried": player.is_ancestor_of(visual), "solid": not body.get_node("Collision").disabled,
			}
	if state.has("order") and state.has("rewards"):
		var health := {}
		for id: String in state.entities:
			if state.entities[id].has("health"):
				health[id] = state.entities[id].health
		var bodies := {}
		for body in zone.get_children():
			var id: String = body.get_meta("entity_id", "")
			if health.has(id):
				bodies[id] = [body.position.x, body.position.y, body.position.z]
		var causes := {}
		for id: String in state.applied_operations:
			var record: Dictionary = state.applied_operations[id]
			if record.has("cause"):
				causes[id] = record.cause
		sample.economy = {
			"order": state.order.status, "damage": state.entities[actor].combat.melee.damage,
			"health": health, "causes": causes, "bodies": bodies,
		}
		for path in ["HUD/Inventory", "HUD/Order"]:
			var label := current_scene.get_node(path) as Label
			if label.is_visible_in_tree():
				sample.hud += label.text + "\n"
	if current_scene.has_node("HUD/GroupOrder") and not state.has("build"):
		var positions := {}
		for body in zone.get_children():
			if body is CharacterBody3D and body.has_meta("entity_id"):
				positions[body.get_meta("entity_id")] = [body.position.x, body.position.z]
		sample.formation = {"selected": Array(selected), "group": group_status, "bodies": positions}
	if state.has("build") and state.has("order") and state.order.has("worker_id"):
		var bus := root.get_node("SignalBus")
		var session := {}
		var work := {}
		bus.emit_signal(&"module_session_3d", session)
		bus.emit_signal(&"module_check_work_3d", state.order.worker_id, work)
		var benches := {}
		for child in zone.get_children():
			if child.has_meta("instance_id") and child is StaticBody3D and not child.get_node("Collision").disabled:
				benches[child.get_meta("instance_id")] = [child.position.x, child.position.z]
		sample.workshop = {
			"mode": session.mode, "cook": state.order.worker_id, "working": work.get("working", false),
			"selected": Array(selected), "group": group_status, "benches": benches,
		}
	if not _advanced.is_empty():
		sample.advanced = Array(_advanced)
	_clip_start.clear()
	_advanced.clear()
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
	if not is_instance_valid(player) or not player.has_node("ActionClips"):
		return
	var playback := player.get_node_or_null("Visual/Model/AnimationPlayer") as AnimationPlayer
	if playback == null or not playback.is_playing() or not player.get_node("Visual").is_visible_in_tree():
		return
	var clip := playback.current_animation
	if not _clip_start.has(clip):
		_clip_start[clip] = playback.current_animation_position
	elif playback.current_animation_position > _clip_start[clip] and not _advanced.has(clip):
		_advanced.append(clip)


# Read only the private worker input. Replay into a detached WorldState so
# neither the stored journal nor the independent staircase route is mutated.
func _check_migration() -> bool:
	var world := root.get_node("WorldState")
	var seed: Dictionary = world.serialize()
	var raw := FileAccess.get_file_as_string("res://h19-copy.txt")
	var digest := raw.sha256_text()
	var registry: Dictionary = JSON.parse_string(FileAccess.get_file_as_string("res://data/extensions_3d.json"))
	if raw.is_empty():
		# An unplayed game has no browser record. Exercise the original spawn
		# projection, before the loader added any floor positions.
		var old := seed.duplicate(true)
		for id: String in registry.positions:
			old.zone_snapshot.positions.erase(id)
		var modes: Dictionary = JSON.parse_string(FileAccess.get_file_as_string("res://data/modes_3d.json"))
		var data: Dictionary = world.Adapter.capture(old, modes.start, false, {}, {})
		raw = world.SaveStore.envelope(seed.world_id, JSON.stringify(data, "", false, true))
	var probe: Node = world.get_script().new()
	probe._state = seed
	var restored: Dictionary = probe._store.check_copy(seed.world_id, raw, probe._decode_save)
	probe.free()
	if restored.is_empty():
		return false
	var migrated: String = world.SaveStore.envelope(seed.world_id, JSON.stringify(restored, "", false, true))
	if migrated.to_utf8_buffer().size() > world.SaveStore.MAX_BYTES:
		return false
	print("Migration3D:ok ", registry.save_revision, " ", digest)
	return true


func _run() -> void:
	if FileAccess.file_exists("res://h19-copy.txt") and not _check_migration():
		push_error("Incompatible 3D save")
		quit(1)
		return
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
	if current_scene.has_node("HUD/Construction") or current_scene.has_node("HUD/GroupOrder"):
		bus.connect(&"module_selection_changed_3d", func(ids): selected = ids)
		bus.connect(&"module_group_order_changed_3d", func(order): group_status = order.status)
	if current_scene.has_node("HUD/Order"):
		bus.connect(&"module_mode_action_3d", func(mode, action, _point): events.append(["input", mode, action]))
		bus.connect(&"module_damaged_3d", func(target, actor, damage, health):
			events.append(["hit", target, actor, str(damage), str(health)]))
		bus.connect(&"module_defeated_3d", func(target, actor, op): events.append(["defeat", target, actor, op]))
	await _capture(1)
	await physics_frame
	var samples := [_observe("", 0)]
	var frame := 1
	for step in plan.route:
		var action: String = step.action
		var start := frame
		if step.has("point"):
			_pointer(step, true)
			_pointer(step, false)
		else:
			_key(action, true)
		for tick in int(step.ticks):
			await physics_frame
			frame += 1
		if not step.has("point"):
			_key(action, false)
		samples.append(_observe(action, frame - start))
	await _capture(frame)
	print("Route3D:report ", JSON.stringify({
		"scene": current_scene.scene_file_path, "display": DisplayServer.get_name(),
		"time_scales": scales, "samples": samples, "trailing_events": events,
	}))
	if current_scene.has_node("ActionSFX"):
		await current_scene.get_node("ActionSFX").drain()
	quit()
