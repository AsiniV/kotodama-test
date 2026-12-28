extends Control
## Viewport coordinates only. The room registry resolves disposable views by ID.
const DRAG_PIXELS := 5.0
const ACCENT := Color(0.39, 1.0, 0.76)
const INK := Color(0.03, 0.09, 0.15)

@onready var _bus := get_node("/root/SignalBus")
@onready var _room := get_parent().get_parent()

var _ids := PackedStringArray()
var _enemy := ""
var _pressed := false
var _start: Vector2
var _cursor: Vector2
var _base_size: float


func _ready() -> void:
	_bus.connect(&"module_selection_input_3d", _pointer)
	_bus.connect(&"module_selection_cancel_3d", _cancel)
	_bus.connect(&"module_group_order_changed_3d", _order)
	visibility_changed.connect(_context)
	get_viewport().size_changed.connect(_cancel)


func _context() -> void:
	_cancel()
	if is_visible_in_tree():
		_base_size = get_viewport().get_camera_3d().size
	else:
		_commit(PackedStringArray())


func _cancel() -> void:
	_pressed = false
	queue_redraw()


func _order(order: Dictionary) -> void:
	_enemy = order.target if order.action == "attack" and order.status == "attacking" else ""
	queue_redraw()


func _blocked(point: Vector2) -> bool:
	if not get_viewport().get_visible_rect().has_point(point):
		return true
	# H08 labels deliberately ignore mouse events. Exclude their actual canvas
	# rectangles even when the GUI passes a press or release to unhandled input.
	# Save notices use a separate CanvasLayer from the mode HUD.
	for layer in _room.get_children():
		if not layer is CanvasLayer:
			continue
		for item in layer.get_children():
			if item == self or not item is Control or not item.is_visible_in_tree():
				continue
			var local: Vector2 = item.get_global_transform_with_canvas().affine_inverse() * point
			if Rect2(Vector2.ZERO, item.size).has_point(local):
				return true
	return false


func _ground_point(screen: Vector2) -> Variant:
	var camera := get_viewport().get_camera_3d()
	var zone := camera.get_parent().get_parent() as Node3D
	var floor_plane := Plane(Vector3.UP, zone.global_position.y)
	return floor_plane.intersects_ray(camera.project_ray_origin(screen), camera.project_ray_normal(screen))


func _pointer(event: InputEventMouse, can_attack: bool) -> void:
	if not is_visible_in_tree():
		return
	if event is InputEventMouseMotion:
		if _pressed:
			_cursor = event.position
			queue_redraw()
		return
	if not event is InputEventMouseButton:
		return
	if event.button_index == MOUSE_BUTTON_LEFT:
		_cursor = event.position
		if event.pressed:
			_start = _cursor
			_pressed = not _blocked(_start)
		elif _pressed:
			_cancel()
			if not _blocked(_cursor):
				_commit(_pick(_cursor))
	elif event.pressed and not _blocked(event.position):
		var camera := get_viewport().get_camera_3d()
		if event.button_index == MOUSE_BUTTON_RIGHT and not _pressed and not _ids.is_empty():
			if can_attack:
				var targets := _pick(event.position, true)
				if not targets.is_empty():
					_bus.emit_signal(&"module_group_attack_3d", _ids.duplicate(), targets[0])
					return
			var point = _ground_point(event.position)
			if point != null:
				_bus.emit_signal(&"module_group_move_3d", _ids.duplicate(), point)
		elif event.button_index in [MOUSE_BUTTON_WHEEL_UP, MOUSE_BUTTON_WHEEL_DOWN]:
			var step := 0.8 if event.button_index == MOUSE_BUTTON_WHEEL_UP else 1.25
			camera.size = clampf(camera.size * step, _base_size * 0.25, _base_size * 2.0)


func _unit(id: String, hostile := false) -> CollisionShape3D:
	var body := _room.view_for(id) as CharacterBody3D
	var player := _room.get_node_or_null(_room.player_path) as CharacterBody3D
	if body == null or player == null or body == player or body.get_parent() != player.get_parent():
		return null
	if body.is_queued_for_deletion() or not body.can_process() or not body.has_meta("team"):
		return null
	var ally: bool = body.get_meta("team") == player.get_meta("team")
	if ally == hostile:
		return null
	var visual := body.get_node_or_null("Visual") as Node3D
	return body.get_node("Collision") if visual != null and visual.is_visible_in_tree() else null


func _project(id: String, hostile := false) -> Vector3:
	var unit := _unit(id, hostile)
	if unit == null:
		return Vector3.ZERO
	var camera := get_viewport().get_camera_3d()
	var center := unit.global_position
	if camera.is_position_behind(center) or not camera.is_position_in_frustum(center):
		return Vector3.ZERO
	var point := camera.unproject_position(center)
	if _blocked(point):
		return Vector3.ZERO
	# Orthographic top view. Use the actual capsule radius at the current zoom.
	var radius: float = unit.shape.radius * unit.global_basis.x.length()
	var edge := camera.unproject_position(center + camera.global_basis.x * radius)
	return Vector3(point.x, point.y, maxf(6.0, point.distance_to(edge)))


func _pick(point: Vector2, hostile := false) -> PackedStringArray:
	var box := Rect2(_start, point - _start).abs()
	var drag := not hostile and _start.distance_to(point) >= DRAG_PIXELS
	var hits := PackedStringArray()
	var best := INF
	var player := _room.get_node(_room.player_path) as CharacterBody3D
	for child in player.get_parent().get_children():
		if not child is CharacterBody3D or not child.has_meta("entity_id"):
			continue
		var id: String = child.get_meta("entity_id")
		if _room.view_for(id) != child:
			continue
		var circle := _project(id, hostile)
		if circle.z <= 0.0:
			continue
		var center := Vector2(circle.x, circle.y)
		if drag:
			if box.has_point(center):
				hits.append(id)
		else:
			var distance := center.distance_to(point)
			if distance <= circle.z and (distance < best or (distance == best and id < hits[0])):
				best = distance
				hits = PackedStringArray([id])
	hits.sort()
	return hits


func _commit(ids: PackedStringArray) -> void:
	if ids == _ids:
		return
	_ids = ids
	queue_redraw()
	_bus.emit_signal(&"module_selection_changed_3d", _ids.duplicate())


func _process(_delta: float) -> void:
	if not is_visible_in_tree() or (_ids.is_empty() and _enemy.is_empty()):
		return
	# An off-screen unit remains selected. Remove a defeated or despawned unit.
	var live := PackedStringArray()
	for id in _ids:
		if _unit(id) != null:
			live.append(id)
	_commit(live)
	queue_redraw()


func _draw() -> void:
	if not _enemy.is_empty():
		var target := _project(_enemy, true)
		if target.z > 0.0:
			var point := Vector2(target.x, target.y)
			var stats := {}
			_bus.emit_signal(&"module_read_combat_3d", _enemy, stats)
			var health := "%s  %d/%d" % [_enemy.left(16), stats.health, stats.max_health]
			var font := get_theme_default_font()
			var at := point + Vector2(target.z + 12.0, 6)
			if at.x + font.get_string_size(health).x > size.x:
				at.x = point.x - target.z - 12.0 - font.get_string_size(health).x
			draw_arc(point, target.z + 5.0, 0, TAU, 48, INK, 5.0, true)
			draw_arc(point, target.z + 5.0, 0, TAU, 48, Color.SALMON, 2.5, true)
			draw_string_outline(font, at, health, HORIZONTAL_ALIGNMENT_LEFT, -1, 16, 5, INK)
			draw_string(font, at, health)
	var circles := {}
	for id in _ids:
		circles[id] = _project(id)
	for id in _ids:
		var circle: Vector3 = circles[id]
		if circle.z > 0.0:
			var center := Vector2(circle.x, circle.y)
			draw_arc(center, circle.z + 5.0, 0, TAU, 48, INK, 5.0, true)
			draw_arc(center, circle.z + 5.0, 0, TAU, 48, ACCENT, 2.5, true)
			var label := id.left(16)
			var font := get_theme_default_font()
			var width := font.get_string_size(label).x
			var at := center + Vector2(-width * 0.5, circle.z + 27.0)
			# A tight column at a group destination can cover the next ring.
			for other: Vector3 in circles.values():
				if other.z <= 0 or other.y <= circle.y:
					continue
				var bounds := Rect2(at - Vector2(0, 16), Vector2(width, 20))
				if bounds.grow(other.z + 6).has_point(Vector2(other.x, other.y)):
					var offset := circle.z + 12.0 if _enemy.is_empty() else -width - circle.z - 12.0
					at = center + Vector2(offset, 6)
					break
			draw_string_outline(font, at, label, HORIZONTAL_ALIGNMENT_LEFT, -1, 16, 5, INK)
			draw_string(font, at, label)
	if _pressed and _start.distance_to(_cursor) >= DRAG_PIXELS:
		var box := Rect2(_start, _cursor - _start).abs()
		draw_rect(box, Color(ACCENT, 0.13))
		draw_rect(box, ACCENT, false, 2.0)
