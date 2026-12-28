extends SceneTree
## Worker snapshot only. Observe the installed bodies and actual H34 pose.
var bus: Node
var world: Node
var player: CharacterBody3D
var actor: CharacterBody3D
var anim: AnimationPlayer
var skeleton: Skeleton3D
var last: Vector3
var sheet: Image
var report := {"frames": [], "hits": [], "starts": [], "modes": [], "max_error_m": 0.0}


func _initialize() -> void:
	_run.call_deferred()


func _key(code: Key, down: bool) -> void:
	var event := InputEventKey.new()
	event.keycode = code
	event.physical_keycode = code
	event.pressed = down
	Input.parse_input_event(event)
	Input.flush_buffered_events()


func _press(code: Key) -> void:
	_key(code, true)
	_key(code, false)


func _click(body: Node3D, button: MouseButton) -> void:
	for down in [true, false]:
		var event := InputEventMouseButton.new()
		event.button_index = button
		event.pressed = down
		event.position = root.get_camera_3d().unproject_position(body.global_position)
		Input.parse_input_event(event)
		Input.flush_buffered_events()


func _ticks(count: int) -> void:
	for i in count:
		await physics_frame


func _motion() -> void:
	var slide := actor.get_position_delta()
	var error := (actor.global_position - last - slide).length()
	report.max_error_m = maxf(report.max_error_m, maxf(error, skeleton.get_bone_global_pose(0).origin.length()))
	last = actor.global_position


func _sample() -> Dictionary:
	var state: Dictionary = world.serialize()
	var pose := skeleton.get_bone_pose_rotation(skeleton.find_bone("ArmR"))
	return {
		"tick": Engine.get_physics_frames(), "body": actor.get_instance_id(), "clip": anim.current_animation,
		"time": anim.current_animation_position, "arm": snappedf(rad_to_deg(pose.get_euler().x), 0.01),
		"x": actor.position.x, "z": actor.position.z, "speed": actor.get_real_velocity().slide(Vector3.UP).length(),
		"hp": state.entities.get("wolf", {}).get("health", 0), "ms": state.get("order", {}).get("remaining_ms", 0),
	}


func _hit(target: String, source: String, damage: int, hp: int) -> void:
	var hit := _sample()
	hit.merge({"source": source, "target": target, "damage": damage, "reported_hp": hp})
	report.hits.append(hit)
	# Reentrant attempts must see both the spent contact and the H15 cooldown.
	bus.emit_signal(&"module_melee_contact_3d", source, actor.get_instance_id(), {})
	bus.emit_signal(&"module_request_melee_3d", source)


func _save(image: Image, index: int) -> void:
	var file := OS.get_cmdline_user_args()[1].path_join("frame-%d.png" % index)
	if image.save_png(file) != OK:
		push_error("Missing H35 frame")


func _frame() -> void:
	await RenderingServer.frame_post_draw
	var image := root.get_texture().get_image()
	var i: int = report.frames.size()
	if i == 0:
		sheet = Image.create(1920, 1080, false, image.get_format())
	sheet.blit_rect(image, Rect2i(0, 0, 960, 540), Vector2i(i % 2 * 960, (i >> 1) * 540))
	report.frames.append(_sample())


func _navigate(point: Vector3) -> void:
	bus.emit_signal(&"module_navigate_3d", player, point)
	await _ticks(8)
	if report.case == "direct":
		report.ordered = _sample()
	elif report.case == "solo" and point == Vector3.ZERO:
		await _frame()
	for i in 120:
		await physics_frame
		if player.global_position.distance_to(point) <= 0.1:
			await _ticks(2)
			return
	push_error("H16 order did not arrive")


func _direct() -> void:
	# Zoom the existing camera. S still routes through H08 and H05.
	var camera := root.get_camera_3d()
	camera.size = 4.3
	camera.get_parent().position = Vector3(0, 1, 0.9)
	camera.get_parent().rotation_degrees = Vector3(-28, 38, 0)
	_press(KEY_SPACE) # Outside metric range even though the capsule overlaps.
	await _ticks(12)
	await _frame()
	_key(KEY_S, true)
	await _ticks(10)
	await _frame()
	_key(KEY_S, false)
	_press(KEY_SPACE)
	_press(KEY_SPACE)
	await _ticks(8)
	await _frame()
	await _ticks(5)
	report.before = _sample()
	await _ticks(28)
	await _frame()
	await _navigate(Vector3(-0.45, 0, 0.6))
	report.arrived = _sample()
	await _ticks(20)
	_press(KEY_SPACE)
	await _ticks(9)
	report.cancel = _sample()
	_press(KEY_E)
	await RenderingServer.frame_post_draw
	_save(root.get_texture().get_image(), 2)
	await _ticks(50)
	report.rts = _sample()
	_press(KEY_E)
	camera.get_parent().rotation.y = 0.0
	_press(KEY_SPACE)
	_key(KEY_W, true)
	await _ticks(10)
	report.retreat = _sample()
	await _ticks(18)
	report.miss = _sample()
	# Hold input against the north wall. Requested velocity alone would still walk.
	await _ticks(90)
	report.wall = _sample()
	_key(KEY_W, false)


func _defend() -> void:
	_press(KEY_E)
	await process_frame
	_click(actor, MOUSE_BUTTON_LEFT)
	_click(current_scene.view_for("wolf"), MOUSE_BUTTON_RIGHT)
	await _ticks(12)
	await _frame()
	for i in 160:
		await physics_frame
		if anim.current_animation == "attack":
			break
	await _ticks(8)
	await _frame()
	for i in 180:
		await physics_frame
		if anim.current_animation == "work":
			break
	_press(KEY_E)


func _cafe() -> void:
	_press(KEY_E)
	await _ticks(16)
	await _frame()
	report.hero_clip = player.get_node("Visual/Model/AnimationPlayer").current_animation
	await _navigate(Vector3.ZERO)
	if report.case == "solo":
		await _frame()
		await _navigate(Vector3(-1.9, 0, 0))
	else:
		await _defend()
	await _ticks(14)
	await _frame()
	for i in 300:
		await physics_frame
		if world.serialize().order.status == "ready":
			break
	await _ticks(6)
	report.ready = _sample()
	report.tea = world.serialize().entities.player.inventory.get("tea", 0)
	await RenderingServer.frame_post_draw
	_save(root.get_texture().get_image(), 2)


func _run() -> void:
	bus = root.get_node("SignalBus")
	world = root.get_node("WorldState")
	report.version = Engine.get_version_info().string
	report.display = DisplayServer.get_name()
	report.renderer = RenderingServer.get_video_adapter_name()
	report.hz = Engine.physics_ticks_per_second
	report.case = world.serialize().world_id
	bus.connect(&"module_mode_changed_3d", func(_old, mode): report.modes.append(mode))
	bus.connect(&"module_melee_started_3d", func(view, id): report.starts.append([Engine.get_physics_frames(), view, id]))
	bus.connect(&"module_damaged_3d", _hit)
	if change_scene_to_file(ProjectSettings.get_setting("application/run/main_scene")) != OK:
		quit(1)
		return
	while current_scene == null:
		await process_frame
	await _ticks(8)
	player = current_scene.view_for("player")
	actor = current_scene.view_for("ada") if report.case == "cafe" else player
	anim = actor.get_node("Visual/Model/AnimationPlayer")
	skeleton = actor.get_node("Visual/Model/Skeleton3D")
	last = actor.global_position
	physics_frame.connect(_motion)
	if report.case == "direct":
		await _direct()
	else:
		await _cafe()
	_save(sheet, 1)
	print("H35 ", JSON.stringify(report))
	quit()
