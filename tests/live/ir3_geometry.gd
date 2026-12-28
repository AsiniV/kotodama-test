extends SceneTree
## Worker-only observer. Measure vertices and query the physics server independently of recipe data.

var space: PhysicsDirectSpaceState3D
var loaded := ""


func _initialize() -> void:
	_measure.call_deferred()


func _xyz(v: Vector3) -> Array:
	return [v.x, v.y, v.z]


func _bounds(node: Node3D, frame := Transform3D.IDENTITY) -> AABB:
	var box := AABB()
	var first := true
	for mesh: MeshInstance3D in node.find_children("*", "MeshInstance3D", true, false):
		var transform := frame * mesh.global_transform
		for surface in mesh.mesh.get_surface_count():
			for v: Vector3 in mesh.mesh.surface_get_arrays(surface)[Mesh.ARRAY_VERTEX]:
				var world := transform * v
				box = AABB(world, Vector3.ZERO) if first else box.expand(world)
				first = false
	return box


func _hit(body: PhysicsBody3D, start: Vector3, end: Vector3) -> Dictionary:
	var hit := space.intersect_ray(PhysicsRayQueryParameters3D.create(start, end))
	if hit.get("collider") != body:
		return {}
	return {"point_m": _xyz(hit.position), "normal": _xyz(hit.normal), "shape_index": hit.shape}


func _inspect(body: PhysicsBody3D) -> Dictionary:
	var visual := body.get_node("Visual") as Node3D
	var collision := body.get_node("Collision") as CollisionShape3D
	var bounds := _bounds(visual)
	var local := _bounds(visual, body.global_transform.affine_inverse())
	var owners := body.get_shape_owners()
	var shapes := 0
	for owner_id in owners:
		shapes += body.shape_owner_get_shape_count(owner_id)
	return {
		"glb": visual.source.resource_path, "body": body.get_class(), "shape": collision.shape.get_class(),
		"shape_owners": owners.size(), "shapes": shapes, "concave": collision.shape is ConcavePolygonShape3D,
		"nested_physics": body.find_children("*", "CollisionObject3D", true, false).size(),
		"meshes": visual.find_children("*", "MeshInstance3D", true, false).size(),
		"min_m": _xyz(bounds.position), "aabb_m": _xyz(bounds.size),
		"local_min_m": _xyz(local.position), "local_aabb_m": _xyz(local.size)
	}


func _rejections(visual: Node3D) -> Dictionary:
	# Negative controls use a detached copy. Keep the actual scene and its resources intact.
	var copy: Node3D = visual.source.instantiate()
	var top := copy.get_node("Top") as MeshInstance3D
	var basis := top.basis
	top.basis = Basis(Vector3.UP, PI) * basis
	var rejected := {"flipped_axes": not visual._valid(copy)}
	top.basis = basis
	top.material_override = StandardMaterial3D.new()
	rejected.material = not visual._valid(copy)
	top.material_override = null
	copy.add_child(StaticBody3D.new())
	rejected.second_body = not visual._valid(copy)
	copy.free()
	return rejected


func _capture(index: int) -> void:
	await RenderingServer.frame_post_draw
	var file := OS.get_cmdline_user_args()[1].path_join("frame-%d.png" % index)
	if root.get_texture().get_image().save_png(file) != OK:
		push_error("Missing geometry frame")


func _measure() -> void:
	root.get_node("SignalBus").connect("module_level_loaded", func(id): loaded = id)
	if change_scene_to_file(ProjectSettings.get_setting("application/run/main_scene")) != OK:
		quit(1)
		return
	while current_scene == null:
		await process_frame
	for i in 12:
		await physics_frame
	var player := get_first_node_in_group("player") as CharacterBody3D
	var zone := player.get_parent()
	var desk := zone.get_node("Entity_desk") as StaticBody3D
	var door := zone.get_node("Entity_door") as AnimatableBody3D
	var hammer := zone.get_node("Entity_hammer") as RigidBody3D
	space = player.get_world_3d().direct_space_state
	for body in [desk, door, player, hammer]:
		if body == null or not body.has_node("Visual/Model"):
			quit(2)
			return
	# H30 measures the imported envelope in its bind pose, independent of idle playback.
	var hero := player.get_node("Visual/Model")
	if not hero.has_node("AnimationPlayer") or not hero.has_node("Skeleton3D"):
		quit(3)
		return
	player.get_node("ClipControl").set_physics_process(false)
	hero.get_node("AnimationPlayer").stop()
	hero.get_node("Skeleton3D").reset_bone_poses()
	await process_frame
	var result := {
		"zone": loaded, "display": DisplayServer.get_name(), "renderer": RenderingServer.get_video_adapter_name(),
		"table": _inspect(desk), "hero": _inspect(player), "door": _inspect(door), "tool": _inspect(hammer),
	}
	result.rejected = _rejections(desk.get_node("Visual"))
	var center := player.global_position + Vector3.UP * 0.9
	result.hero.on_floor = player.is_on_floor()
	result.hero.boot_y_m = []
	for boot in ["Boot0", "Boot1"]:
		var foot := hero.find_child(boot, true, false) as MeshInstance3D
		result.hero.boot_y_m.append((foot.global_transform * foot.get_aabb()).position.y)
	result.hero.visor_m = _xyz(hero.find_child("Visor", true, false).global_position)
	result.hero.hit = _hit(player, center + Vector3.RIGHT, center)
	result.table.hit = _hit(desk, desk.global_position + Vector3.UP * 1.5, desk.global_position)
	result.tool.hit = _hit(hammer, hammer.to_global(Vector3.RIGHT), hammer.global_position)
	var hinge := door.global_position
	var closed := hinge + Vector3(0.85, 1, 0)
	result.door.closed_hit = _hit(door, closed + Vector3.BACK, closed - Vector3.BACK)
	# Zoom the existing camera only for the two evidence frames.
	root.get_camera_3d().size = 5.7
	await _capture(1)
	var panel := door.get_node("Visual/Model/Panel") as MeshInstance3D
	var edge := Vector3.RIGHT * panel.get_aabb().end.x
	var pin := -edge
	var initial := panel.to_global(pin)
	result.door.hinge_m = _xyz(initial)
	result.door.closed_edge_m = _xyz(panel.to_global(edge))
	var drift := 0.0
	for i in range(1, 31):
		await physics_frame
		door.rotation.y = PI * i / 60.0
		drift = maxf(drift, initial.distance_to(panel.to_global(pin)))
	for i in 3:
		await physics_frame
	result.door.max_drift_m = maxf(drift, initial.distance_to(panel.to_global(pin)))
	result.door.open_edge_m = _xyz(panel.to_global(edge))
	result.door.open_aabb_m = _xyz(_bounds(door.get_node("Visual")).size)
	result.door.cleared = _hit(door, closed + Vector3.BACK, closed - Vector3.BACK).is_empty()
	var opened := hinge + Vector3(0, 1, -0.85)
	result.door.open_hit = _hit(door, opened + Vector3.RIGHT, opened - Vector3.RIGHT)
	await _capture(2)
	var before := hammer.global_position.y
	hammer.apply_central_impulse(Vector3.UP * 2.0)
	for i in 8:
		await physics_frame
	result.tool.rise_m = hammer.global_position.y - before
	print("H30 ", JSON.stringify(result))
	quit()
