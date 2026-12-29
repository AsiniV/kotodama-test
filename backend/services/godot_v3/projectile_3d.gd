extends Node3D
## One pool per room session. Only the current physical view may launch or receive a shot.

class Shot extends MeshInstance3D:
	var ticket := 0
	var shooter: CharacterBody3D
	var velocity: Vector3
	var origin: Vector3
	var elapsed: float
	var lifetime: float
	var ray := PhysicsRayQueryParameters3D.new()


var _pool: Array[Shot] = []
@onready var _room := get_parent()
@onready var _bus := get_node("/root/SignalBus")


func _ready() -> void:
	var stats := {}
	var player := _room.get_node(_room.player_path)
	_bus.emit_signal(&"module_read_combat_3d", player.get_meta("entity_id"), stats)
	var tracer := SphereMesh.new()
	tracer.radius = 0.035
	tracer.height = 0.07
	var paint := StandardMaterial3D.new()
	paint.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	paint.albedo_color = Color("ffdb58")
	tracer.material = paint
	for i in stats.shot_capacity:
		var shot := Shot.new()
		shot.mesh = tracer
		shot.hide()
		shot.ray.hit_from_inside = true
		add_child(shot)
		_pool.append(shot)
	_bus.connect(&"module_mode_action_3d", _on_action)
	_bus.connect(&"module_mode_changed_3d", _clear)


func _on_action(_mode: String, action: String, _position: Vector2) -> void:
	if action != "shoot":
		return
	var actor := _room.get_node_or_null(_room.player_path) as CharacterBody3D
	if actor == null or not actor.can_process() or actor.is_queued_for_deletion():
		return
	for shot in _pool:
		if shot.ticket != 0:
			continue
		var launch := {}
		_bus.emit_signal(&"module_request_shot_3d", actor.get_meta("entity_id"), launch)
		if not launch.has("ticket"):
			return
		shot.ticket = launch.ticket
		shot.shooter = actor
		shot.ray.exclude = [actor.get_rid()]
		shot.origin = launch.origin
		shot.global_position = shot.origin
		shot.velocity = launch.direction * launch.speed
		shot.elapsed = 0.0
		shot.lifetime = launch.lifetime
		shot.show()
		return


func _finish(shot: Shot, target_id := "") -> void:
	# Return the slot before listeners can fire again. Stale tickets cannot spend its next shot.
	var ticket := shot.ticket
	shot.ticket = 0
	shot.shooter = null
	shot.hide()
	_bus.emit_signal(&"module_finish_shot_3d", ticket, target_id)


func _clear(_previous: String, _current: String) -> void:
	for shot in _pool:
		if shot.ticket != 0:
			_finish(shot)


func _physics_process(delta: float) -> void:
	for shot in _pool:
		if shot.ticket == 0:
			continue
		if not is_instance_valid(shot.shooter) or shot.shooter != _room.get_node_or_null(_room.player_path) \
				or not shot.shooter.can_process() or shot.shooter.is_queued_for_deletion():
			_finish(shot)
			continue
		# Sweep only the remaining lifetime, including the fractional last tick.
		shot.elapsed = minf(shot.elapsed + delta, shot.lifetime)
		shot.ray.from = shot.global_position
		# Measure from the launch point to avoid accumulating Vector3 rounding error.
		shot.ray.to = shot.origin + shot.velocity * shot.elapsed
		var hit := get_world_3d().direct_space_state.intersect_ray(shot.ray)
		if not hit.is_empty():
			shot.global_position = hit.position
			# The first solid stops the round, including walls, allies and noncombatants.
			var body := hit.collider as PhysicsBody3D
			var id := ""
			if body != null and body.has_meta("entity_id") and body.can_process() and not body.is_queued_for_deletion():
				var candidate: String = body.get_meta("entity_id")
				if _room.view_for(candidate) == body:
					id = candidate
			_finish(shot, id)
			continue
		shot.global_position = shot.ray.to
		if shot.lifetime - shot.elapsed < 1e-9:
			_finish(shot)
