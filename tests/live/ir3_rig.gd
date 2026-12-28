extends Node
## Snapshot-only observer shared by X11 and Web. No synthetic transforms or bone poses.

var body: CharacterBody3D
var skeleton: Skeleton3D
var player: AnimationPlayer
var origin: Transform3D
var rig_origin: Transform3D
var max_drift := 0.0
var web := OS.has_feature("web")


func _capture(label: String) -> void:
	if web:
		var window := JavaScriptBridge.get_interface("window")
		window.rigPose = label
		while window.rigPose == label:
			await get_tree().process_frame
	elif label in ["walk", "attack"]:
		var path := OS.get_cmdline_user_args()[1]
		var file := "frame-1.png" if label == "walk" else "frame-2.png"
		if get_viewport().get_texture().get_image().save_png(path.path_join(file)) != OK:
			push_error("Missing native frame")


func _sample() -> Dictionary:
	var root := skeleton.get_bone_global_pose(0)
	var delta := origin.affine_inverse() * body.global_transform
	var rig_delta := rig_origin.affine_inverse() * skeleton.global_transform
	for t: Transform3D in [root, delta, rig_delta]:
		max_drift = maxf(max_drift, t.origin.length())
		if not t.basis.is_equal_approx(Basis.IDENTITY):
			push_error("Root rotated or scaled")
	var angles := []
	for i in range(1, skeleton.get_bone_count()):
		var rotation := skeleton.get_bone_pose_rotation(i).get_euler()
		angles.append(snappedf(rad_to_deg(rotation.y if i == 1 else rotation.x), 0.01))
	var arm := skeleton.find_child("Arm1", true, false) as MeshInstance3D
	var point := body.to_local(arm.global_position)
	return {"time": player.current_animation_position, "degrees": angles, "arm_m": [point.x, point.y, point.z]}


func _ready() -> void:
	var tree := get_tree()
	while tree.current_scene == null:
		await tree.process_frame
	for i in 8:
		await tree.physics_frame
	body = tree.get_first_node_in_group("player")
	var world := tree.current_scene
	var visual := body.get_node("Visual") as Node3D
	if not visual.has_node("Model"):
		print("H34 rejected")
		tree.quit(1)
		return
	skeleton = visual.get_node("Model/Skeleton3D")
	player = visual.get_node("Model/AnimationPlayer")
	origin = body.global_transform
	rig_origin = skeleton.global_transform
	var result := {
		"display": DisplayServer.get_name(), "renderer": RenderingServer.get_video_adapter_name(),
		"initial": player.current_animation, "bones": {}, "clips": {},
		"meshes": skeleton.find_children("*", "MeshInstance3D", true, false).size(),
		"shapes": body.get_shape_owners().size(),
	}
	for i in skeleton.get_bone_count():
		result.bones[skeleton.get_bone_name(i)] = skeleton.get_bone_parent(i)
	# Zoom the existing view to make even idle motion measurable.
	var camera := get_viewport().get_camera_3d()
	camera.size = 3.1
	camera.get_parent().position = body.position + Vector3.UP * 0.9
	camera.get_parent().rotation_degrees = Vector3(-18, 30, 0)
	# Suspend gameplay only while this library probe manually seeks every key.
	body.get_node("ClipControl").set_physics_process(false)
	player.callback_mode_process = AnimationMixer.ANIMATION_CALLBACK_MODE_PROCESS_MANUAL
	for clip in ["idle", "walk", "attack", "work"]:
		player.stop()
		player.play(clip)
		var length := player.current_animation_length
		var samples := []
		var between := {}
		for step in 5:
			var interval := length / 4.0
			if step == 1:
				interval /= 2.0
				player.advance(interval)
				await RenderingServer.frame_post_draw
				between = _sample()
			player.advance(0.0 if step == 0 else interval)
			await RenderingServer.frame_post_draw
			samples.append(_sample())
			if step == 0 and clip == "idle":
				await _capture("rest")
			if step == 1:
				await _capture(clip)
		player.advance(length / 8.0)
		result.clips[clip] = {"length": length, "samples": samples, "between": between,
			"playing_after_end": player.is_playing(), "after_end": player.current_animation_position}
	result.max_drift_m = max_drift
	result.skeletons = world.find_children("*", "Skeleton3D", true, false).size()
	result.players = world.find_children("*", "AnimationPlayer", true, false).size()
	# Return control to H35. H05 receives exactly 20 commands on the engine clock.
	body.get_node("ClipControl").set_physics_process(true)
	await tree.physics_frame
	var bus := get_node("/root/SignalBus")
	for tick in 20:
		bus.emit_signal(&"module_desired_move_3d", body, &"ai", Vector3.RIGHT)
		await tree.physics_frame
	result.physics_m = body.global_position.x - origin.origin.x
	result.walk_s = player.current_animation_position
	var stopped := body.global_position
	for tick in 10:
		await tree.physics_frame
	result.release_m = stopped.distance_to(body.global_position)
	print("H34 ", JSON.stringify(result))
	if not web:
		tree.quit()
