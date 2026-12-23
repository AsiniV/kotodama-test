extends Node
## A source of world-space intent only. InputManager installs the Core bindings.

@onready var _body := get_parent() as CharacterBody3D
@onready var _bus := get_node("/root/SignalBus")


func _physics_process(_delta: float) -> void:
	var stick := Input.get_vector("move_left", "move_right", "move_up", "move_down")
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
