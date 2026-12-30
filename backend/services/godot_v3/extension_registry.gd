extends RefCounted
## Only the trusted builder can install a registry. No paths or scripts in extension data.
const Style := preload("res://scripts/modules/style_3d.gd")
const REGISTRY := "data/extensions_3d.json"
const PACK := "/kotodama-floor.pck"
const FILES := [REGISTRY, "data/modules/floor/manifest.json",
	"scenes/floor_landing.tscn", "scenes/zone_upper_hall.tscn"]
static var _root := ""


static func _select_root() -> String:
	# Select once per engine session, before WorldState reads the save. The
	# trusted release page supplies pins independently of the downloaded file.
	if not OS.has_feature("web") or not FileAccess.file_exists(PACK):
		return "res://"
	var pins := JavaScriptBridge.get_interface("KotodamaFloor")
	if pins == null:
		return "res://"
	var version := Engine.get_version_info()
	if version.major != 4 or version.minor != 3 or FileAccess.get_sha256(PACK) != pins.sha \
			or FileAccess.get_sha256("res://data/world_3d.json") != pins.world \
			or FileAccess.get_sha256("res://data/modes_3d.json") != pins.modes:
		print("Floor pack rejected: incompatible host or bytes")
		return "res://"
	# The whole-archive pin binds the four exact paths and all subresources.
	# Reserve the entire directory, including names already cached as resources.
	var root := "res://kotodama_floor_" + String(pins.registry)
	if DirAccess.dir_exists_absolute(root) or FileAccess.file_exists(root) \
			or FileAccess.file_exists("res://" + REGISTRY):
		print("Floor pack rejected: occupied namespace")
		return "res://"
	root += "/"
	for file: String in FILES:
		if FileAccess.file_exists(root + file) or ResourceLoader.has_cached(root + file) \
				or ResourceLoader.exists(root + file):
			print("Floor pack rejected: occupied path")
			return "res://"
	if not ProjectSettings.load_resource_pack(PACK, false) or FileAccess.get_sha256(root + REGISTRY) != pins.registry:
		print("Floor pack rejected: mount failed")
		return "res://"
	print("Floor pack mounted: ", pins.sha)
	return root


static func zone_path(zone: String) -> String:
	var root := _root if zone == "upper_hall" and not _root.is_empty() else "res://"
	return root + "scenes/zone_%s.tscn" % zone


static func _read() -> Dictionary:
	if _root.is_empty():
		_root = _select_root()
	if not FileAccess.file_exists(_root + REGISTRY):
		return {}
	return JSON.parse_string(FileAccess.get_file_as_string(_root + REGISTRY))


static func seed(state: Dictionary) -> void:
	var registry := _read()
	if not registry.is_empty():
		state.entities.merge(registry.entities)
		state.zone_snapshot.positions.merge(registry.positions)
		state.modules = registry.modules
		if registry.has("resources"):
			state.resources.merge(registry.resources)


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
	_add_positions(data, registry.host, registry.positions)
	if registry.has("workshop_positions"):
		_add_positions(data, "upper_hall", registry.workshop_positions)


static func _add_positions(data: Dictionary, zone: String, additions: Dictionary) -> void:
	var active: Dictionary = data.zone_snapshot
	var positions = active.get("positions") if is_same(active.get("zone_id"), zone) else data.inactive_zones.get(zone)
	if not positions is Dictionary:
		return # Unvisited zone. The packed scene supplies the initial positions.
	for id: String in additions:
		if positions.has(id):
			return # Partial groups must still fail H19 validation.
	positions.merge(additions)


static func attach(zone: Node3D) -> void:
	var registry := _read()
	if registry.is_empty():
		return
	var id: String = zone.get_meta("zone_id")
	if id == registry.host:
		var landing := (load(_root + "scenes/floor_landing.tscn") as PackedScene).instantiate()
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

			if registry.modules.has("workshop"):
				_workshop(zone, registry.modules.has("recipe"))


static func _workshop(zone: Node3D, has_recipe: bool) -> void:
	var supply := zone.get_node("Entity_m8_workshop_supply") as StaticBody3D
	var press := zone.get_node("Entity_m8_workshop_press") as StaticBody3D
	supply.get_node("Visual").hide()
	press.get_node("Visual").hide()
	_box(supply, Vector3(0, 0.45, 0), Vector3(1, 0.9, 1), "Oak")
	for x in [-0.28, 0.0, 0.28]:
		_box(supply, Vector3(x, 1.0, 0), Vector3(0.21, 0.2, 0.64), "Tool")
	_box(press, Vector3(0, 0.4, 0), Vector3(1.2, 0.8, 1.0), "Steel")
	for x in [-0.45, 0.45]:
		_box(press, Vector3(x, 1.2, 0), Vector3(0.16, 0.8, 0.3), "Station")
	_box(press, Vector3(0, 1.56, 0), Vector3(1.2, 0.24, 0.6), "Tool")
	_box(press, Vector3(0, 1.29, 0), Vector3(0.5, 0.3, 0.45), "Ribbon")
	_label(supply, "E   Blank · 1 coin")
	_label(press, "E   Press · Blank to pendant" if has_recipe else "Workshop · Press")


static func _label(body: StaticBody3D, text: String) -> void:
	var sign := body.get_node_or_null("Nameplate") as Label3D
	if sign == null:
		sign = Label3D.new()
		body.add_child(sign)
	sign.text = text
	sign.position = Vector3(0, 2.55, 0)
	sign.billboard = BaseMaterial3D.BILLBOARD_ENABLED
	sign.font_size = 30
	sign.outline_size = 10
	sign.pixel_size = 0.012


static func _box(parent: Node3D, center: Vector3, size: Vector3, paint: String) -> void:
	var box := BoxMesh.new()
	box.size = size
	box.material = Style.paint(paint)
	var visual := MeshInstance3D.new()
	visual.position = center
	visual.mesh = box
	parent.add_child(visual)
