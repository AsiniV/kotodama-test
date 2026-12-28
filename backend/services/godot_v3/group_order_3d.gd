extends Label
## Snapshot the selection once. Only H17 can start and stop a member's H16 path.
const Navigator := preload("res://scripts/modules/navigation_3d.gd")
const SPACING := 1.15 # Two 35 cm capsules plus arrival tolerances and clearance.
const HEADWAY := 0.55 # Seconds between launches at H05's 3 m/s.
const ACTIVE := ["queued", "moving", "engaged"]

@onready var _bus := get_node("/root/SignalBus")
@onready var _room := get_parent().get_parent()

var _serial := 0
var _target: Vector3
var _enemy := ""
var _enemy_view := 0
var _members := {}
var _views := {}
var _queue: Array[String] = []
var _planning := false
var _wait := 0.0


func _ready() -> void:
	process_physics_priority = -2
	set_physics_process(false)
	_bus.connect(&"module_group_move_3d", _move)
	_bus.connect(&"module_group_attack_3d", _attack)
	_bus.connect(&"module_navigation_finished_3d", _finished)
	_bus.connect(&"module_mode_changed_3d", _mode_changed)


func _mode_changed(_previous: String, _current: String) -> void:
	_cancel()
	hide()


func _unit(id: String) -> CharacterBody3D:
	var body := _room.view_for(id) as CharacterBody3D
	var player := _room.get_node(_room.player_path) as CharacterBody3D
	if body == null or body.get_parent() != player.get_parent() or body.get_meta("brain", "") != "worker":
		return null
	if body.get_meta("team", "") != player.get_meta("team") or not body.can_process() or body.is_queued_for_deletion():
		return null
	var navigator := body.get_node_or_null("Navigator") as NavigationAgent3D
	var visual := body.get_node_or_null("Visual") as MeshInstance3D
	if navigator == null or not navigator.is_physics_processing() or not body.is_physics_processing():
		return null
	if visual == null or not visual.is_visible_in_tree():
		return null
	if _views.get(id, body.get_instance_id()) != body.get_instance_id():
		return null
	return body


func _release(id: String, reason: String) -> void:
	_members[id].status = reason
	var body := _room.view_for(id) as CharacterBody3D
	if body != null and body.get_instance_id() == _views.get(id):
		_bus.emit_signal(&"module_group_control_3d", body, false, {})


func _cancel() -> void:
	if not is_physics_processing():
		return
	for id: String in _members:
		if _members[id].status in ACTIVE:
			_release(id, "cancelled")
	_publish("cancelled")


func _move(ids: PackedStringArray, point: Vector3) -> void:
	if ids.is_empty() or not point.is_finite():
		return
	_start(ids, point)


func _opponent(id: String) -> CharacterBody3D:
	var body := _room.view_for(id) as CharacterBody3D
	var player := _room.get_node(_room.player_path) as CharacterBody3D
	if body == null or body.get_parent() != player.get_parent() or not body.can_process() or body.is_queued_for_deletion():
		return null
	if not body.has_meta("team") or body.get_meta("team") == player.get_meta("team"):
		return null
	var visual := body.get_node_or_null("Visual") as MeshInstance3D
	return body if visual != null and visual.is_visible_in_tree() else null


func _attack(ids: PackedStringArray, target_id: String) -> void:
	var opponent := _opponent(target_id)
	if ids.is_empty() or opponent == null:
		return
	_start(ids, opponent.global_position, target_id, opponent.get_instance_id())


func _start(ids: PackedStringArray, point: Vector3, enemy := "", instance := 0) -> void:
	_cancel()
	_serial += 1
	_target = point
	_enemy = enemy
	_enemy_view = instance
	_members.clear()
	_views.clear()
	_queue.clear()
	_planning = enemy.is_empty()
	_wait = 0.0
	for id in ids:
		if _members.has(id):
			continue
		var body := _unit(id)
		_members[id] = {"status": "unavailable"}
		if body == null:
			continue
		var result := {}
		if not enemy.is_empty():
			result.target_id = enemy
		_bus.emit_signal(&"module_group_control_3d", body, true, result)
		if result.get("accepted", false):
			_views[id] = body.get_instance_id()
			_members[id].status = "queued" if enemy.is_empty() else "engaged"
	_publish()


func _publish(status := "") -> void:
	var count := 0
	var pending := false
	var lines := PackedStringArray()
	for id: String in _members:
		var state: String = _members[id].status
		pending = pending or state in ACTIVE
		if state in ["arrived", "engaged", "released"]:
			count += 1
		if lines.size() < 4:
			lines.append("%s   %s" % [id.left(16), state])
	var action := "move" if _enemy.is_empty() else "attack"
	if status.is_empty():
		if pending:
			status = "moving" if _enemy.is_empty() else "attacking"
		elif count == _members.size():
			status = "completed"
		else:
			status = "partial" if count else "failed"
	set_physics_process(pending)
	var title := "Move %d" % _serial if _enemy.is_empty() else "Attack %d   ·   %s" % [_serial, _enemy.left(16)]
	text = "%s   ·   %s   %d/%d\n%s" % [title, status, count, _members.size(), "\n".join(lines)]
	show()
	_bus.emit_signal(&"module_group_order_changed_3d", {
		"id": _serial, "action": action, "target": _target if _enemy.is_empty() else _enemy,
		"status": status, "members": _members.duplicate(true)
	})


func _finished(body: CharacterBody3D, goal: Vector3, reason: String) -> void:
	var id: String = body.get_meta("entity_id")
	if _views.get(id) != body.get_instance_id():
		return
	if _members[id].status == "engaged":
		_release(id, reason)
		_publish()
		return
	if _members[id].status != "moving":
		return
	if goal != _members[id].target:
		return
	_members[id].status = "unavailable" if reason == "zone_changed" else reason
	_publish()


func _path(map: RID, start: Vector3, goal: Vector3) -> PackedVector3Array:
	var path := NavigationServer3D.map_get_path(map, start, goal, true)
	# Reject a partial path before looking for offsets. An island click must
	# never turn into an order to walk to the near side of the separating wall.
	if path.is_empty() or path[-1].distance_to(goal) > Navigator.ARRIVAL:
		return PackedVector3Array()
	return path


func _slots(map: RID, forward: Vector3, zone: Node3D) -> Array[Vector3]:
	var slots: Array[Vector3] = []
	# Fill both flanks before the centre so the leader leaves the approach clear.
	var side := forward.cross(Vector3.UP)
	var offsets: Array[Vector3] = [-side, side, Vector3.ZERO, forward, -forward]
	if _queue.size() == 1:
		offsets.push_front(offsets.pop_at(2))
	for step in [1, -1, 3, -3]:
		offsets.append(forward.rotated(Vector3.UP, step * PI / 4))
	for offset in offsets:
		var point := _target + offset * SPACING
		if _path(map, _target, point).is_empty():
			continue
		var clear := true
		for other in slots:
			if point.distance_to(other) < 1.0:
				clear = false
		if not clear:
			continue
		for actor in zone.get_children():
			if not actor is CharacterBody3D or not actor.can_process() or actor.get_meta("entity_id") in _queue:
				continue
			var shape := actor.get_node("Collision") as CollisionShape3D
			var scale := shape.global_basis.get_scale()
			var radius: float = shape.shape.radius * maxf(scale.x, scale.z)
			if point.distance_to(actor.global_position) < radius + 0.5:
				clear = false
		if clear:
			slots.append(point)
			if slots.size() == _queue.size():
				break
	return slots


func _plan(zone: Node3D, delta: float) -> bool:
	var region := zone.get_node("Walkable") as NavigationRegion3D
	var map := region.get_navigation_map()
	var iteration := NavigationServer3D.map_get_iteration_id(map)
	if iteration == 0 or iteration == region.get_meta("before_sync", 0):
		_wait += delta
		if _wait < 2.0:
			return false
		for id: String in _members:
			if _members[id].status == "queued":
				_release(id, "map_unavailable")
		return true

	var lengths := {}
	var forward := zone.global_basis.x
	var shortest := INF
	for id: String in _members:
		if _members[id].status != "queued":
			continue
		var path := _path(map, _unit(id).global_position, _target)
		if path.is_empty():
			_release(id, "unreachable")
			continue
		var length := 0.0
		for i in range(1, path.size()):
			length += path[i - 1].distance_to(path[i])
		lengths[id] = length
		_queue.append(id)
		if length < shortest and path.size() > 1:
			var leg := (path[-1] - path[-2]).slide(Vector3.UP)
			if not leg.is_zero_approx():
				forward = leg.normalized()
			shortest = length
	_queue.sort_custom(func(a, b): return lengths[a] < lengths[b] or (lengths[a] == lengths[b] and a < b))
	if not _queue.is_empty():
		var slots := _slots(map, forward, zone)
		while _queue.size() > slots.size():
			_release(_queue.pop_back(), "no_space")
		for i in _queue.size():
			_members[_queue[i]].target = slots[i]
	_wait = 0.0
	return true


func _defeated(id: String) -> bool:
	var stats := {}
	_bus.emit_signal(&"module_read_combat_3d", id, stats)
	return stats.get("health", -1) == 0


func _physics_process(delta: float) -> void:
	var changed := false
	for id: String in _members:
		if _members[id].status in ACTIVE and _unit(id) == null:
			_release(id, "fallen" if _defeated(id) else "unavailable")
			_queue.erase(id)
			changed = true
	if not _enemy.is_empty():
		var opponent := _opponent(_enemy)
		if opponent == null or opponent.get_instance_id() != _enemy_view:
			for id: String in _members:
				if _members[id].status == "engaged":
					_release(id, "released")
			_publish("victory" if _defeated(_enemy) else "target_lost")
		elif changed:
			_publish()
		return
	if _planning:
		_planning = not _plan(_room.get_node(_room.player_path).get_parent(), delta)
		changed = changed or not _planning
	if not _planning and not _queue.is_empty():
		_wait -= delta
		if _wait <= 0.0:
			var id: String = _queue.pop_front()
			_members[id].status = "moving"
			_wait = HEADWAY
			_bus.emit_signal(&"module_navigate_3d", _unit(id), _members[id].target)
			changed = true
	if changed:
		_publish()
