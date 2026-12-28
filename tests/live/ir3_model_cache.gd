extends SceneTree
## Worker-only observation of the imported instances, independent of the recipe manifest.

var loaded := ""


func _initialize() -> void:
	_measure.call_deferred()


func _measure() -> void:
	root.get_node("SignalBus").connect("module_level_loaded", func(id): loaded = id)
	if change_scene_to_file(ProjectSettings.get_setting("application/run/main_scene")) != OK:
		quit(1)
		return
	while current_scene == null:
		await process_frame
	for i in 12:
		await physics_frame
	var zone := get_first_node_in_group("player").get_parent()
	var bodies := {}
	var before := {}
	var scenes := {}
	var meshes := {}
	var instances := {}
	var samples := {}
	for body in zone.get_children():
		if not body is StaticBody3D or not body.has_meta("entity_id"):
			continue
		var id: String = body.get_meta("entity_id")
		var visual := body.get_node("Visual") as Node3D
		var model := visual.get_node("Model") as Node3D
		var seat := model.get_node("Seat") as MeshInstance3D
		var collider := body.get_node("Collision") as CollisionShape3D
		bodies[id] = body
		before[id] = model.global_transform
		instances[model.get_instance_id()] = true
		scenes[visual.source.get_instance_id()] = visual.source.resource_path
		meshes[seat.mesh.get_instance_id()] = true
		var p := model.global_position
		var z := model.global_basis.z
		samples[id] = {
			"position": [p.x, p.y, p.z], "axis_z": [z.x, z.y, z.z],
			"parts": model.get_child_count(), "solid": collider.shape is BoxShape3D and not collider.disabled,
		}
	var camera := root.get_camera_3d()
	camera.size = 7.5
	camera.global_position.y -= 0.9
	await RenderingServer.frame_post_draw
	var file := OS.get_cmdline_user_args()[1].path_join("frame-1.png")
	if root.get_texture().get_image().save_png(file) != OK:
		quit(2)
		return

	var first := bodies["chair00"] as StaticBody3D
	first.position.x += 0.45
	first.rotate_y(0.35)
	await physics_frame
	var changed := []
	for id in bodies:
		var model := bodies[id].get_node("Visual/Model") as Node3D
		if not model.global_transform.is_equal_approx(before[id]):
			changed.append(id)
	var result := {
		"zone": loaded, "renderer": RenderingServer.get_video_adapter_name(),
		"scenes": scenes.values(), "seat_meshes": meshes.size(), "instances": instances.size(),
		"transforms": samples, "changed": changed,
	}
	print("H32 ", JSON.stringify(result))
	quit()
