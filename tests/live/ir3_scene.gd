extends SceneTree
## Trusted observer in the worker's private input snapshot. No movement or scene overrides.

var loaded_zone := ""


func _initialize() -> void:
	_observe.call_deferred()


func _observe() -> void:
	var main: String = ProjectSettings.get_setting("application/run/main_scene", "")
	root.get_node("SignalBus").connect("module_level_loaded", func(id): loaded_zone = id)
	if main.is_empty() or change_scene_to_file(main) != OK:
		quit(1)
		return
	while current_scene == null:
		await process_frame
	await physics_frame
	var world := current_scene as Node3D
	var player := world.get_node(world.get("player_path")) as CharacterBody3D
	var zone := player.get_parent() as Node3D
	var camera := root.get_camera_3d()
	var shape := player.get_node("Collision") as CollisionShape3D
	var visual := player.get_node("Visual") as MeshInstance3D
	if world.scene_file_path != main or loaded_zone != zone.get_meta("zone_id") \
			or get_nodes_in_group("player") != [player] or not shape.shape is CapsuleShape3D \
			or not visual.mesh is CapsuleMesh or not shape.global_transform.is_equal_approx(visual.global_transform) \
			or world.find_children("*", "Camera3D") != [camera] or not camera.is_current() \
			or not camera.is_position_in_frustum(visual.global_position):
		push_error("Wrong scene, player binding, capsule, camera or SignalBus event")
		quit(1)
		return

	var space := world.get_world_3d().direct_space_state
	var origin := player.global_position + Vector3.UP
	var ray := PhysicsRayQueryParameters3D.create(origin, origin + 4 * Vector3.DOWN, 1, [player.get_rid()])
	var hit := space.intersect_ray(ray)
	if hit.get("collider") != zone.get_node("Floor"):
		push_error("No floor beneath player")
		quit(1)
		return
	# Check the actual edges of every visible prop, including the rotated, scaled workshop bench.
	var bodies := {}
	for item in zone.find_children("Entity_*", "CollisionObject3D"):
		var mesh := item.get_node("Visual") as MeshInstance3D
		var collider := item.get_node("Collision") as CollisionShape3D
		if not mesh.global_transform.is_equal_approx(collider.global_transform):
			push_error("Detached visual: " + str(item.name))
			quit(1)
			return
		var edge := mesh.mesh.get_aabb().end.x
		var outer := mesh.to_global(Vector3.RIGHT * edge * 1.1)
		var inner := mesh.to_global(Vector3.RIGHT * edge * 0.9)
		var probe := PhysicsRayQueryParameters3D.create(outer, inner)
		probe.collide_with_areas = true
		if space.intersect_ray(probe).get("collider") != item:
			push_error("Shape missed visual boundary: " + str(item.name))
			quit(1)
			return
		bodies[item.get_meta("entity_id")] = item.get_class()
	await RenderingServer.frame_post_draw
	var frame := root.get_texture().get_image()
	var file := OS.get_cmdline_user_args()[1].path_join("frame-1.png")
	if frame == null or frame.save_png(file) != OK:
		quit(1)
		return
	var center := Vector2i(camera.unproject_position(visual.global_position))
	print("H04 ", JSON.stringify({
		"scene": world.scene_file_path, "zone": loaded_zone, "player": world.get_path_to(player),
		"camera": world.get_path_to(camera), "floor": world.get_path_to(hit.collider),
		"display": DisplayServer.get_name(), "shape": shape.shape.get_class(),
		"player_pixel": [center.x, center.y], "verified_bodies": bodies,
		"spawn": [player.global_position.x, player.global_position.y, player.global_position.z],
	}))
	quit()
