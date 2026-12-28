extends RefCounted
## Temporary physics space. No live player, input adapter or room registry in this scene.
const Extensions := preload("res://scripts/modules/extension_registry.gd")
var viewport := SubViewport.new()
var zone: Node3D
var camera: Camera3D
var spawn: Transform3D


func prepare(room: Node, player: CharacterBody3D, edge: Dictionary) -> String:
	# WorldId is validated by v3. A route can never supply a resource path.
	var path := "res://scenes/zone_%s.tscn" % edge.zone
	if not ResourceLoader.exists(path, "PackedScene"):
		return "resource"
	var scene := ResourceLoader.load(path, "PackedScene") as PackedScene
	if scene == null or not scene.can_instantiate():
		return "resource"
	var root := scene.instantiate()
	if not root is Node3D or root.get_meta("zone_id", "") != edge.zone or root.has_node("Player"):
		if root != null:
			root.free()
		return "resource"
	zone = root
	Extensions.attach(zone)
	viewport.own_world_3d = true
	viewport.render_target_update_mode = SubViewport.UPDATE_DISABLED
	viewport.size = room.get_viewport().get_visible_rect().size
	viewport.add_child(zone)
	var bus := room.get_node("/root/SignalBus")
	# Restore solid placements before testing the entry in the isolated World3D.
	bus.emit_signal(&"module_restore_builds_3d", zone)
	for entity in zone.get_children():
		if entity.has_meta("entity_id"):
			var saved := {}
			bus.emit_signal(&"module_restore_position_3d", edge.zone, entity.get_meta("entity_id"), saved)
			if saved.has("position"):
				entity.position = saved.position
	var entry := zone.get_node_or_null("Entity_" + edge.entry) as Node3D
	if entry == null or entry.get_meta("entity_id", "") != edge.entry or not entry.transform.is_finite():
		return "spawn"
	spawn = entry.transform
	camera = zone.get_node_or_null("View/Camera3D") as Camera3D
	if camera == null or not camera.get_parent() is Node3D or not zone.is_visible():
		return "context"
	room.add_child(viewport)
	# Wait for physics registration in the isolated world, even for co-located rooms.
	await room.get_tree().physics_frame
	if not is_instance_valid(player):
		return "inactive"
	return _check_spawn(player)


func _check_spawn(player: CharacterBody3D) -> String:
	var space := zone.get_world_3d().direct_space_state
	var feet := zone.global_transform * spawn
	var floor_body := zone.get_node_or_null("Floor") as StaticBody3D
	if not feet.is_finite() or not feet.basis.y.normalized().is_equal_approx(Vector3.UP):
		return "spawn"
	var ray := PhysicsRayQueryParameters3D.create(feet.origin + 0.1 * Vector3.UP, feet.origin + 0.1 * Vector3.DOWN)
	var hit := space.intersect_ray(ray)
	if floor_body == null or hit.get("collider") != floor_body or hit.position.distance_to(feet.origin) > 0.001:
		return "floor"
	var collision := player.get_node_or_null("Collision") as CollisionShape3D
	if collision == null or collision.disabled or not collision.shape is CapsuleShape3D:
		return "spawn"
	var query := PhysicsShapeQueryParameters3D.new()
	query.shape = collision.shape
	query.transform = feet * collision.transform
	query.exclude = [floor_body.get_rid()]
	if not space.intersect_shape(query, 1).is_empty():
		return "spawn"
	return ""


func discard() -> void:
	# The successful zone has already moved to the main viewport.
	viewport.free()
