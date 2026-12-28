extends Node3D
## The registry belongs to this room, including when a single view is replaced.
const Extensions := preload("res://scripts/modules/extension_registry.gd")
@export_node_path("CharacterBody3D") var player_path: NodePath
var _views := {}


func _enter_tree() -> void:
	# Select the saved zone before any camera, brain or combat view starts.
	var session := {}
	get_node("/root/SignalBus").emit_signal(&"module_session_3d", session)
	var player := get_node(player_path) as CharacterBody3D
	var zone := player.get_parent()
	if session.zone != zone.get_meta("zone_id"):
		var scene := load("res://scenes/zone_%s.tscn" % session.zone) as PackedScene
		zone.remove_child(player)
		zone.free()
		zone = scene.instantiate()
		zone.add_child(player)
		add_child(zone)
		move_child(zone, 0)
		player_path = get_path_to(player)
	Extensions.attach(zone)
	# Install saved transforms before registering the bodies with physics.
	for child in zone.get_children():
		_bind(child)


func _snapshot(positions: Dictionary, _goals: Dictionary) -> void:
	for id: String in _views:
		var point := view_for(id).position
		if point.is_finite():
			positions[id] = [point.x, point.y, point.z]


func _notice(message: String) -> void:
	if message.is_empty():
		return
	var layer := CanvasLayer.new()
	var label := Label.new()
	label.text = message
	label.position = Vector2(24, 200)
	label.add_theme_constant_override("outline_size", 6)
	label.mouse_filter = Control.MOUSE_FILTER_IGNORE
	layer.add_child(label)
	add_child(layer)
	print(message)


func _ready() -> void:
	var player := get_node(player_path) as CharacterBody3D
	var zone := player.get_parent()
	zone.child_entered_tree.connect(_bind)
	zone.child_exiting_tree.connect(_unbind)
	var bus := get_node("/root/SignalBus")
	var session := {}
	bus.emit_signal(&"module_session_3d", session)
	_notice(session.message)
	bus.connect(&"module_save_notice_3d", _notice)
	bus.connect(&"module_snapshot_3d", _snapshot)
	bus.connect(&"module_check_interaction_3d", _check_interaction)
	bus.connect(&"module_check_melee_3d", _check_melee)
	bus.connect(&"module_target_position_3d", _target_position)
	bus.connect(&"module_brain_context_3d", _brain_context)
	bus.connect(&"module_install_zone_3d", _install_zone)
	bus.emit_signal("module_level_loaded", zone.get_meta("zone_id"))


func view_for(entity_id: String) -> Node3D:
	return _views.get(entity_id)


func _target_position(id: String, result: Dictionary) -> void:
	var target := view_for(id)
	if target != null and not target.is_queued_for_deletion():
		result.point = target.global_position


func _brain_context(body: CharacterBody3D, station_id: String, result: Dictionary) -> void:
	# Only installed views participate. No node references escape the room registry.
	if view_for(body.get_meta("entity_id")) != body or not body.can_process() or body.is_queued_for_deletion():
		return
	result.installed = true
	var station := view_for(station_id)
	if station != null and not station.is_queued_for_deletion():
		result.station = station.global_position
		result.in_reach = station.get_node("Interactable").in_reach(body)
	var sphere := body.get_node_or_null("Melee/Collision") as CollisionShape3D
	if sphere == null:
		return
	var reach: float = sphere.shape.radius
	# Explicit squad orders can pursue beyond the autonomous aggro radius.
	var focus: String = result.get("focus", "")
	var best := maxf(4.0, reach) if focus.is_empty() else INF
	for id: String in _views:
		if not focus.is_empty() and id != focus:
			continue
		var target := view_for(id)
		if not target.has_meta("team") or target.get_meta("team") == body.get_meta("team"):
			continue
		if not target.can_process() or target.is_queued_for_deletion():
			continue
		var distance := body.global_position.distance_to(target.global_position)
		if distance > best or (distance == best and result.has("enemy") and id > result.enemy):
			continue
		best = distance
		result.enemy = id
		result.point = target.global_position
		result.in_range = distance <= reach


func _check_melee(actor_id: String, result: Dictionary) -> void:
	# Resolve actual overlaps only in the active registry, never in the staged World3D.
	var actor := view_for(actor_id)
	if actor == null or not actor.can_process() or actor.is_queued_for_deletion():
		return
	var area := actor.get_node_or_null("Melee") as Area3D
	if area == null or not area.monitoring:
		return
	if actor.has_node("ClipControl"):
		result.view = actor.get_instance_id()
		result.views = {}
	var distances := {}
	for target in area.get_overlapping_bodies():
		if target == actor or not target is CharacterBody3D or not target.has_meta("entity_id"):
			continue
		var id: String = target.get_meta("entity_id")
		if view_for(id) == target and target.can_process() and not target.is_queued_for_deletion():
			distances[id] = actor.global_position.distance_squared_to(target.global_position)
			if result.has("views"):
				result.views[id] = target.get_instance_id()
	result.distances = distances


func _check_interaction(owner_id: String, actor_id: String, result: Dictionary) -> void:
	var player := view_for(actor_id) as CharacterBody3D
	var target := view_for(owner_id)
	if player == null or target == null or not player.has_node("InteractInput"):
		return
	var area := target.get_node_or_null("Interactable")
	if area != null and area.in_reach(player):
		result.position = player.position


func _bind(view: Node) -> void:
	if not view is Node3D or not view.has_meta("entity_id"):
		return
	var entity_id: String = view.get_meta("entity_id")
	if _views.has(entity_id):
		return
	var zone_id: String = view.get_parent().get_meta("zone_id")
	var result := {}
	get_node("/root/SignalBus").emit_signal(&"module_restore_position_3d", zone_id, entity_id, result)
	if result.has("position"):
		view.position = result.position
		_views[entity_id] = view


func _unbind(view: Node) -> void:
	if not view.has_meta("entity_id"):
		return
	var entity_id: String = view.get_meta("entity_id")
	if view_for(entity_id) != view:
		return
	_views.erase(entity_id)
	var zone_id: String = view.get_parent().get_meta("zone_id")
	get_node("/root/SignalBus").emit_signal(&"module_record_position_3d", zone_id, entity_id, view.position)


func _install_zone(zone: Node3D, spawn: Transform3D, result: Dictionary) -> void:
	var player := get_node(player_path) as CharacterBody3D
	var source := player.get_parent()
	var leaving := {}
	var entering := {}
	for id: String in _views:
		if _views[id] != player:
			leaving[id] = _views[id].position
	for entity in zone.get_children():
		if entity.has_meta("entity_id"):
			entering[entity.get_meta("entity_id")] = entity.position
	entering[player.get_meta("entity_id")] = spawn.origin
	get_node("/root/SignalBus").emit_signal(&"module_commit_zone_3d",
		source.get_meta("zone_id"), zone.get_meta("zone_id"), leaving, entering, result)
	if not result.get("ok", false):
		return

	# The incoming snapshot now owns the player. Never record the old body's exit into it.
	source.child_entered_tree.disconnect(_bind)
	source.child_exiting_tree.disconnect(_unbind)
	_views.clear()
	player.reparent(zone, false)
	player.transform = spawn
	player.velocity = Vector3.ZERO
	player_path = get_path_to(player)
	zone.child_entered_tree.connect(_bind)
	zone.child_exiting_tree.connect(_unbind)
	for child in zone.get_children():
		_bind(child)
