extends SceneTree
## Private worker driver. Never copied into the deliverable.

func _initialize() -> void:
	_run.call_deferred()


func _run() -> void:
	var scene: String = ProjectSettings.get_setting("application/run/main_scene")
	if DisplayServer.get_name() != "X11" or change_scene_to_file(scene) != OK:
		quit(1)
		return
	while current_scene == null:
		await process_frame
	await physics_frame
	for tick in range(1, 49):
		if tick == 2 or tick == 36:
			var key := InputEventKey.new()
			key.physical_keycode = KEY_D
			key.keycode = KEY_D
			key.pressed = tick == 2
			Input.parse_input_event(key)
		if tick == 40 and InputMap.has_action("attack"):
			Input.action_press("attack")
		await process_frame
		if tick != 1 and tick != 48:
			continue
		await RenderingServer.frame_post_draw
		var camera: Node = root.get_camera_3d()
		if camera == null:
			camera = root.get_camera_2d()
		if camera == null or current_scene == null:
			quit(1)
			return
		var image := root.get_texture().get_image()
		var path := OS.get_cmdline_user_args()[1].path_join("frame-%d.png" % tick)
		if image == null or image.save_png(path) != OK:
			quit(1)
			return
		var framing: Array
		if camera is Camera3D:
			framing = [camera.fov, camera.near, camera.far]
		else:
			framing = [camera.zoom.x, camera.zoom.y]
		var state := {"tick": tick, "scene": current_scene.scene_file_path,
				"camera": camera.get_class(), "view": str(camera.global_transform),
				"framing": framing, "poses": [], "audio": []}
		# Include the trusted audio autoload as well as local emitters.
		for child in root.find_children("*", "", true, false):
			if child is Skeleton3D and child.is_visible_in_tree():
				for index in child.get_bone_count():
					state.poses.append([child.get_bone_name(index), str(child.get_bone_global_pose(index))])
			if child is AnimatedSprite2D and child.is_visible_in_tree():
				state.poses.append([child.animation, child.frame])
			if child is AnimationPlayer:
				state.poses.append(child.current_animation)
			if child is AudioStreamPlayer or child is AudioStreamPlayer2D or child is AudioStreamPlayer3D:
				if child.playing and child.stream:
					state.audio.append(child.stream.resource_path)
		print("ReleaseProbe ", JSON.stringify(state))
	# Drain the trusted 3D bus and release 2D streams before shutdown.
	if current_scene.has_node("ActionSFX"):
		await current_scene.get_node("ActionSFX").drain()
	unload_current_scene()
	await create_timer(0.2).timeout
	quit()
