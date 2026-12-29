extends "res://scripts/modules/game_mode_manager.gd"
## F requests a local graph transition. Only a physics tick can approve the pad.
signal module_flight_axis_3d(value: float)
signal module_fell_3d(body: CharacterBody3D, below: Vector3)

const LAND_DISTANCE := 0.20
var _toggle := false
var _keys := {}
var _notice := ""
var _seconds := 0.0


func _ready() -> void:
	super._ready()
	_bus.connect(&"module_fell_3d", _fell)
	var zone := _player().get_parent()
	for pad in zone.get_children():
		if not pad.has_meta("flight_pad"):
			continue
		var launch: bool = pad.get_meta("flight_pad") == zone.get_meta("flight").launch_id
		var ring := TorusMesh.new()
		ring.inner_radius = 1.29
		ring.outer_radius = 1.43
		ring.material = Style.paint("Tool" if launch else "Pad")
		var mark := MeshInstance3D.new()
		mark.mesh = ring
		mark.position.y = 0.40
		pad.add_child(mark)
		var sign := Label3D.new()
		sign.text = "%s   ·   %.1f m" % [String(pad.get_meta("flight_pad")).left(16), maxf(0.0, pad.position.y + 0.4)]
		sign.position = Vector3(0, 0.5, -2.35)
		sign.billboard = BaseMaterial3D.BILLBOARD_ENABLED
		sign.font_size = 34
		sign.pixel_size = 0.012
		pad.add_child(sign)


func _fell(body: CharacterBody3D, _below: Vector3) -> void:
	if body == _player():
		_clear_input()
		_notice = "Back at launch"
		_seconds = 1.5


func _clear_input() -> void:
	super._clear_input()
	_keys.clear()
	_toggle = false


func _notification(what: int) -> void:
	if what == NOTIFICATION_APPLICATION_FOCUS_OUT:
		_keys.clear()
		_toggle = false


func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventKey and event.physical_keycode in [KEY_F, KEY_SPACE, KEY_C]:
		var code: Key = event.physical_keycode
		if not event.pressed:
			_keys.erase(code)
		elif not event.echo and _enabled():
			if code == KEY_F:
				_toggle = true
			elif _direct("land"):
				_keys[code] = true
		get_viewport().set_input_as_handled()
		return
	super._unhandled_input(event)


func _physics_process(delta: float) -> void:
	if not _enabled():
		return
	_seconds -= delta
	if _toggle:
		_toggle = false
		var accepted := false
		for trigger: String in _routes():
			var edge: Dictionary = _routes()[trigger]
			var result := {}
			_bus.emit_signal(&"module_request_mode_3d", edge.target, trigger, edge.action, result)
			if result.ok:
				accepted = true
				break
		_notice = "" if accepted else "Pad unavailable"
		_seconds = 1.0
	super._physics_process(delta)
	if _direct("land"):
		_bus.emit_signal(&"module_flight_axis_3d", float(_keys.has(KEY_SPACE)) - float(_keys.has(KEY_C)))
		_caption = "Flight   %.2f m     WASD  Move     Space / C  Up / Down     F  Land" % _player().position.y
	else:
		_caption = "Walk     WASD  Move     F  Take off"
	_label.text = _caption + ("     " + _notice if _seconds > 0 else "")


func _request(target: String, trigger: String, action: String, result: Dictionary) -> void:
	result.ok = false
	if not _enabled() or not Engine.is_in_physics_frame() or not _direct(action):
		result.reason = "inactive"
		return
	var body := _player()
	if (action == "takeoff" and not body.is_on_floor()) or not _safe_pad(body, trigger):
		result.reason = "unsafe_pad"
		return
	# H08/H09 still own action, condition, context preparation and the actual commit.
	super._request(target, trigger, action, result)


func _safe_pad(body: CharacterBody3D, trigger: String) -> bool:
	var space := body.get_world_3d().direct_space_state
	var feet := body.global_position
	var ray := PhysicsRayQueryParameters3D.create(feet + 0.05 * Vector3.UP, feet + LAND_DISTANCE * Vector3.DOWN)
	ray.exclude = [body.get_rid()]
	var hit := space.intersect_ray(ray)
	if hit.is_empty() or hit.normal.dot(Vector3.UP) < 0.999 or hit.position.y > feet.y + 0.002:
		return false
	var pad := hit.collider as StaticBody3D
	if pad == null or pad.get_meta("flight_pad", "") != trigger:
		return false
	var collision := body.get_node("Collision") as CollisionShape3D
	var capsule := collision.shape as CapsuleShape3D
	var box := pad.get_node("Collision").shape as BoxShape3D
	var point := pad.to_local(hit.position).abs()
	if point.x + capsule.radius > box.size.x / 2 or point.z + capsule.radius > box.size.z / 2:
		return false
	# A center ray alone can miss a solid touching the side or head at touchdown.
	var query := PhysicsShapeQueryParameters3D.new()
	query.shape = capsule
	query.transform = collision.global_transform
	query.transform.origin += hit.position - feet
	query.exclude = [body.get_rid(), pad.get_rid()]
	return space.intersect_shape(query, 1).is_empty()
