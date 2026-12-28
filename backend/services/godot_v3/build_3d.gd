extends "res://scripts/modules/rts_selection.gd"
## H21's top camera, HUD exclusion and zoom, with a construction cursor instead of a marquee.
const SIZE := Vector3(2, 1, 1)
const REASONS := {
	"ok": "Ready", "placed": "Placed", "occupied": "Occupied", "wall": "Wall clearance",
	"outside": "Outside workshop", "blocked": "Obstructed", "support": "Missing support",
	"funds": "Insufficient funds", "inactive": "Unavailable",
}

@onready var _panel := get_node("../Build") as Label
var _turn := 0
var _pending := {}
var _ghost := Node3D.new()
var _tint := StandardMaterial3D.new()
var _price := ""
var _currency := ""
var _balance := 0
var _placed := Vector3.INF
var _plot: Rect2


func _ready() -> void:
	super()
	var rules := {}
	_bus.emit_signal(&"module_read_build_3d", rules)
	_currency = rules.price.keys()[0]
	_plot = rules.plot
	_price = "%d %s" % [rules.price[_currency], _currency.left(16)]
	_bus.connect(&"module_inventory_3d", _inventory)
	_bus.connect(&"module_rotate_build_3d", _rotate)
	_bus.connect(&"module_check_build_3d", _check_site)
	_bus.connect(&"module_restore_builds_3d", _restore)
	_bus.connect(&"module_built_3d", _built)
	_restore(_zone())
	_ghost.name = "Preview"
	_ghost.hide()
	_tint.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_tint.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_visual(_ghost, true)
	add_child(_ghost)


func _zone() -> Node3D:
	return _room.get_node(_room.player_path).get_parent()


func _inventory(_resources: Dictionary, items: Dictionary) -> void:
	_balance = items.get(_currency, 0)


func _context() -> void:
	super()
	_turn = 0
	_panel.visible = is_visible_in_tree()
	_cursor = get_viewport().get_mouse_position()


func _cancel() -> void:
	super()
	_pending.clear()
	_placed = Vector3.INF
	_ghost.hide()


func _rotate() -> void:
	_turn = (_turn + 1) % 4
	_placed = Vector3.INF


func _pointer(event: InputEventMouse, can_attack: bool) -> void:
	if not is_visible_in_tree():
		return
	_cursor = event.position
	if event is InputEventMouseButton and event.button_index == MOUSE_BUTTON_LEFT:
		if event.pressed and not event.double_click and _pending.is_empty() and not _blocked(_cursor):
			# Freeze the target on press. Run physics queries on the next physics tick.
			var point = _ground_point(_cursor)
			if point != null:
				_pending = {"point": _zone().to_local(point), "turn": _turn}
		return
	super(event, can_attack)


func _physics_process(_delta: float) -> void:
	if not is_visible_in_tree():
		return
	queue_redraw()
	var commit := not _pending.is_empty()
	var point = _ground_point(_cursor)
	if not commit and (point == null or _blocked(_cursor)):
		_ghost.hide()
		_panel.modulate = Color.WHITE
		_panel.text = "Workbench    ·    Cost %s    ·    Wallet %d" % [_price, _balance]
		return
	var local: Vector3 = _pending.point if commit else _zone().to_local(point)
	var turn: int = _pending.get("turn", _turn)
	_pending.clear()
	var result := {}
	_bus.emit_signal(&"module_build_3d", local, turn, commit, result)
	if not result.has("center"):
		_ghost.hide()
		return
	var center: Vector3 = result.center
	if commit or center != _placed:
		_placed = center if result.has("instance_id") else Vector3.INF
	var reason: String = "placed" if center == _placed else result.reason
	var valid := reason in ["ok", "placed"]
	var color := ACCENT if valid else Color.SALMON
	_panel.modulate = color
	_panel.text = "Workbench    ·    Cost %s    ·    Wallet %d    ·    %d°    ·    %s" % [
		_price, _balance, turn * 90, REASONS[reason],
	]
	_tint.albedo_color = Color(color, 0.72)
	_ghost.global_transform = _zone().global_transform * _pose(center, turn)
	_ghost.visible = reason != "placed"


func _draw() -> void:
	# The top camera is aligned to the local grid, including after H21 pan and zoom.
	var camera := get_viewport().get_camera_3d()
	var zone := _zone()
	var start := camera.unproject_position(zone.to_global(Vector3(_plot.position.x, 0, _plot.position.y)))
	var end := camera.unproject_position(zone.to_global(Vector3(_plot.end.x, 0, _plot.end.y)))
	draw_rect(Rect2(start, end - start), Color(ACCENT, 0.58), false, 1.5, true)
	if not _ghost.visible:
		return
	# Keep the outline and facing marker legible even over an occupied cell.
	var points := PackedVector2Array()
	for xz in [Vector2(-1, -0.5), Vector2(1, -0.5), Vector2(1, 0.5), Vector2(-1, 0.5), Vector2(-1, -0.5)]:
		points.append(camera.unproject_position(_ghost.to_global(Vector3(xz.x, 0, xz.y))))
	draw_polyline(points, INK, 4.0, true)
	draw_polyline(points, _panel.modulate, 2.0, true)
	var tip := points[2].lerp(points[3], 0.5)
	var side := (points[2] - points[3]).normalized() * 7
	var base := tip + (points[1] - points[2]).normalized() * 9
	draw_colored_polygon(PackedVector2Array([tip, base - side, base + side]), INK)


func _pose(center: Vector3, turn: int) -> Transform3D:
	return Transform3D(Basis(Vector3.UP, turn * PI / 2.0), center)


func _check_site(zone_id: String, center: Vector3, turn: int, result: Dictionary) -> void:
	var zone := _zone()
	if not is_visible_in_tree() or zone.get_meta("zone_id") != zone_id:
		return
	var pose := zone.global_transform * _pose(center, turn)
	var floor_body := zone.get_node_or_null("Floor") as StaticBody3D
	var space := zone.get_world_3d().direct_space_state
	result.reason = "support"
	if floor_body == null:
		return
	# All four feet must touch the actual H09 floor, even in translated and yawed rooms.
	for x in [-0.95, 0.95]:
		for z in [-0.45, 0.45]:
			var foot := pose * Vector3(x, 0, z)
			var ray := PhysicsRayQueryParameters3D.create(foot + Vector3.UP * 0.1, foot - Vector3.UP * 0.1)
			var hit := space.intersect_ray(ray)
			if hit.get("collider") != floor_body or hit.position.distance_to(foot) > 0.001:
				return
	result.reason = "blocked"
	var query := PhysicsShapeQueryParameters3D.new()
	var shape := BoxShape3D.new()
	# Adjacent cells share a face. Exclude only the floor and this contact tolerance.
	shape.size = SIZE - Vector3.ONE * 0.002
	query.shape = shape
	query.transform = pose.translated_local(Vector3.UP * 0.5)
	query.collide_with_areas = true
	query.exclude = [floor_body.get_rid()]
	if not space.intersect_shape(query, 1).is_empty():
		return
	# H09 entry markers have no physics body. Reserve clearance for the returning capsule.
	for node in zone.get_children():
		if node is Marker3D:
			var offset: Vector3 = pose.affine_inverse() * node.global_position
			if absf(offset.x) < 1.35 and absf(offset.z) < 0.85:
				return
	result.reason = "ok"


func _built(_record: Dictionary) -> void:
	_restore(_zone())


func _restore(zone: Node3D) -> void:
	var rules := {}
	_bus.emit_signal(&"module_read_build_3d", rules)
	if rules.zone != zone.get_meta("zone_id"):
		return
	for record: Dictionary in rules.placements:
		var name := "Workbench_" + String(record.instance_id).replace(":", "_")
		if zone.has_node(name):
			continue
		var body := StaticBody3D.new()
		body.name = name
		body.set_meta("instance_id", record.instance_id)
		body.transform = _pose(Vector3(record.x, 0, record.z), record.turn)
		var collision := CollisionShape3D.new()
		var shape := BoxShape3D.new()
		shape.size = SIZE
		collision.shape = shape
		collision.position.y = 0.5
		body.add_child(collision)
		_visual(body, false)
		zone.add_child(body)


func _visual(parent: Node3D, preview: bool) -> void:
	var wood := StandardMaterial3D.new()
	wood.albedo_color = Color("c27b45")
	var steel := StandardMaterial3D.new()
	steel.albedo_color = Color("36546a")
	for x in [-0.84, 0.84]:
		for z in [-0.34, 0.34]:
			_box(parent, Vector3(x, 0.37, z), Vector3(0.14, 0.74, 0.14), steel)
	_box(parent, Vector3(0, 0.81, 0), Vector3(2, 0.14, 1), wood)
	# A raised tool rail and a vise mark the back and the left end from above.
	_box(parent, Vector3(0, 0.94, -0.44), Vector3(2, 0.12, 0.12), steel)
	_box(parent, Vector3(-0.7, 0.94, 0.32), Vector3(0.32, 0.12, 0.3), steel)
	if preview:
		for piece: MeshInstance3D in parent.get_children():
			piece.material_override = _tint
			piece.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF


func _box(parent: Node3D, at: Vector3, size: Vector3, material: Material) -> void:
	var piece := MeshInstance3D.new()
	var box := BoxMesh.new()
	box.size = size
	box.material = material
	piece.mesh = box
	piece.position = at
	parent.add_child(piece)
