extends RefCounted
## Only the trusted builder can install a registry. No paths or scripts in extension data.
const Style := preload("res://scripts/modules/style_3d.gd")
const REGISTRY := "res://data/extensions_3d.json"


static func _read() -> Dictionary:
	if not FileAccess.file_exists(REGISTRY):
		return {}
	return JSON.parse_string(FileAccess.get_file_as_string(REGISTRY))


static func seed(state: Dictionary) -> void:
	var registry := _read()
	if not registry.is_empty():
		state.entities.merge(registry.entities)
		state.zone_snapshot.positions.merge(registry.positions)
		state.modules = registry.modules


static func modes() -> Dictionary:
	var plan: Dictionary = JSON.parse_string(FileAccess.get_file_as_string("res://data/modes_3d.json"))
	for route: Dictionary in _read().get("routes", []):
		if not plan.routes.has(route.zone):
			plan.routes[route.zone] = {}
		if not plan.routes[route.zone].has(route.mode):
			plan.routes[route.zone][route.mode] = {}
		plan.routes[route.zone][route.mode][route.trigger] = route.edge
	return plan


static func migrate(data: Dictionary) -> void:
	# H19 validates the complete projection afterwards, including the original journal.
	var registry := _read()
	if registry.is_empty() or not data.get("zone_snapshot") is Dictionary or not data.get("inactive_zones") is Dictionary:
		return
	var active: Dictionary = data.zone_snapshot
	var positions = active.get("positions") if is_same(active.get("zone_id"), registry.host) \
		else data.inactive_zones.get(registry.host)
	if not positions is Dictionary:
		return
	for id: String in registry.positions:
		if positions.has(id):
			return
	positions.merge(registry.positions)


static func attach(zone: Node3D) -> void:
	var registry := _read()
	if registry.is_empty():
		return
	var id: String = zone.get_meta("zone_id")
	if id == registry.host:
		var landing := (load("res://scenes/floor_landing.tscn") as PackedScene).instantiate()
		for child in landing.get_children():
			landing.remove_child(child)
			child.owner = null
			zone.add_child(child)
			if child is Area3D and zone.has_meta("build_exits"):
				zone.get_meta("build_exits").append(child.get_meta("entity_id"))
		landing.free()
	for route: Dictionary in registry.routes:
		if route.zone != id:
			continue
		var stairs := zone.get_node("Entity_" + route.trigger) as Area3D
		stairs.get_node("Visual").hide()
		var up: bool = id == registry.host
		for i in 5:
			var height := 0.19 * (i + 1 if up else 5 - i)
			_box(stairs, Vector3(0, height / 2, 0.6 - i * 0.3), Vector3(1.35, height, 0.30),
				"Station" if i % 2 == 0 else "Oak")
		var sign := stairs.get_node_or_null("Sign") as Label3D
		if sign == null:
			sign = Label3D.new()
			stairs.add_child(sign)
		sign.text = "E   Upstairs" if up else "E   Downstairs"
		sign.position = Vector3(0, 1.65, 0) if up else Vector3(1.7, 1.35, 0)
		sign.billboard = BaseMaterial3D.BILLBOARD_ENABLED
		sign.font_size = 34
		sign.outline_size = 12
		sign.pixel_size = 0.012
		if not up:
			for table: String in registry.modules.floor.objects:
				var body := zone.get_node("Entity_" + table) as StaticBody3D
				body.get_node("Visual").hide()
				_box(body, Vector3(0, 0.9, 0), Vector3(1.3, 0.16, 1.3), "Station")
				_box(body, Vector3(0, 0.45, 0), Vector3(0.38, 0.9, 0.38), "Oak")
				_box(body, Vector3(0, 1.11, 0), Vector3(0.2, 0.26, 0.2), "Cream")


static func _box(parent: Node3D, center: Vector3, size: Vector3, paint: String) -> void:
	var box := BoxMesh.new()
	box.size = size
	box.material = Style.paint(paint)
	var visual := MeshInstance3D.new()
	visual.position = center
	visual.mesh = box
	parent.add_child(visual)
