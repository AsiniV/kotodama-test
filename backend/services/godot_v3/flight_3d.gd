extends "res://scripts/modules/walk_3d.gd"
## Only installed on the implicit player of an island room. H05 owns every ground step.

@onready var _bus := get_node("/root/SignalBus")
@onready var _limits: Dictionary = get_parent().get_meta("flight")
@onready var _ground_slides := max_slides
var _flying := false
var _vertical := 0.0
var _lift_to := 0.0


func _ready() -> void:
	super._ready()
	_bus.connect(&"module_mode_changed_3d", _mode_changed)
	_bus.connect(&"module_flight_axis_3d", _axis)


func _mode_changed(previous: String, current: String) -> void:
	_flying = current == "flight"
	# Take off clear of the pad at half speed. Restoring a saved hover needs no lift.
	_lift_to = position.y + 0.5 if _flying and previous == "walk" else 0.0
	# One sweep in air stops on contact and updates CharacterBody's floor state.
	max_slides = 1 if _flying else _ground_slides
	motion_mode = MOTION_MODE_FLOATING if _flying else MOTION_MODE_GROUNDED
	velocity = Vector3.ZERO
	_vertical = 0.0


func _axis(value: float) -> void:
	if _flying and is_finite(value):
		_vertical = clampf(value, -1.0, 1.0)


func _physics_process(delta: float) -> void:
	if not _flying:
		super._physics_process(delta)
		if position.y < _limits.fall_y:
			# Consume the crossing before notifying listeners, including reentrant ones.
			var below := position
			position = get_parent().get_meta("respawn")
			velocity = Vector3.ZERO
			_bus.emit_signal(&"module_fell_3d", self, below)
		return

	# H05 projects camera input into world XZ. Never carry a ground AI order across a flight.
	velocity = _player * float(_limits.speed)
	_player = Vector3.ZERO
	_ai = Vector3.ZERO
	velocity.y = _vertical * float(_limits.vertical_speed)
	if _vertical != 0.0 or position.y >= _lift_to:
		_lift_to = 0.0
	elif _lift_to > 0.0:
		velocity.y = minf(_limits.vertical_speed * 0.5, (_lift_to - position.y) / delta)
	_vertical = 0.0
	velocity = velocity.limit_length(_limits.speed)
	var height := clampf(position.y + velocity.y * delta, 0.0, _limits.max_height)
	velocity.y = (height - position.y) / delta
	if move_and_slide():
		velocity = Vector3.ZERO
