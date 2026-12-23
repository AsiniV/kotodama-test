extends Node
## A source of world-space intent only. InputManager installs the Core bindings.

@onready var _body := get_parent() as CharacterBody3D
@onready var _bus := get_node("/root/SignalBus")


func _ready() -> void:
	_bus.connect(&"module_move_input_3d", _move)


func _move(stick: Vector2) -> void:
	var camera := get_viewport().get_camera_3d()
	if stick.is_zero_approx() or camera == null:
		return

	var forward := -camera.global_basis.z.slide(Vector3.UP)
	if forward.is_zero_approx():
		# Looking straight down, screen up still defines forward.
		forward = camera.global_basis.y.slide(Vector3.UP)
	forward = forward.normalized()
	var right := forward.cross(Vector3.UP)
	_bus.emit_signal(&"module_desired_move_3d", _body, &"player", right * stick.x - forward * stick.y)
