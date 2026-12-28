extends CharacterBody3D
## Send module_desired_move_3d(body, source, world_direction) on SignalBus
## before each physics step. Active player input takes priority over an AI order.
## Each source replaces its previous request. Neither survives the step.

const COMMAND := &"module_desired_move_3d"
const WALK_SPEED := 3.0 # meters per second

var _player := Vector3.ZERO
var _ai := Vector3.ZERO
var _entered_at: int
@onready var _managed := has_meta("brain")


func _enter_tree() -> void:
	_entered_at = Engine.get_physics_frames()


func _ready() -> void:
	# Consume after all default-priority physics sources, regardless of scene order.
	process_physics_priority = 1
	var bus := get_node("/root/SignalBus")
	if not bus.has_signal(COMMAND):
		bus.add_user_signal(COMMAND, [
			{"name": "body", "type": TYPE_OBJECT},
			{"name": "source", "type": TYPE_STRING_NAME},
			{"name": "world_direction", "type": TYPE_VECTOR3},
		])
	bus.connect(COMMAND, _request_walk)


func _request_walk(body: CharacterBody3D, source: StringName, world_direction: Vector3) -> void:
	if body != self or not world_direction.is_finite():
		return
	world_direction.y = 0.0
	# Managed bodies receive only the winning intent of their own navigator.
	if _managed:
		if source == &"brain":
			_ai = world_direction.limit_length()
		return
	match source:
		&"player":
			_player = world_direction.limit_length()
		&"ai":
			_ai = world_direction.limit_length()


func _physics_process(delta: float) -> void:
	var direction := _ai if _player.is_zero_approx() else _player
	_player = Vector3.ZERO
	_ai = Vector3.ZERO
	# After H09 reparenting, the physics server still sees the player at the
	# old door until the next tick. An arriving actor must not slide on it.
	if _managed and Engine.get_physics_frames() == _entered_at:
		return
	velocity.x = direction.x * WALK_SPEED
	velocity.z = direction.z * WALK_SPEED
	if not is_on_floor():
		velocity.y += get_gravity().y * delta
	move_and_slide()
