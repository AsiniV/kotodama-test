extends "res://scripts/core/player_controller.gd"
## Attach to the player CharacterBody2D and pass movement parameters to apply_ir_config().

signal module_moved(player: CharacterBody2D, displacement: Vector2)
signal module_motion_changed(player: CharacterBody2D, moving: bool)
signal module_landed(player: CharacterBody2D)

var _moving := false


func _ready() -> void:
	super._ready()
	var bus := get_node_or_null("/root/SignalBus")
	if bus == null:
		push_warning("Movement: SignalBus is unavailable")
		return
	for channel in get_signal_list():
		if channel.name not in [&"module_moved", &"module_motion_changed", &"module_landed"]:
			continue
		if not bus.has_signal(channel.name):
			bus.add_user_signal(channel.name, channel.args)
		Signal(self, channel.name).connect(Signal(bus, channel.name).emit)


func apply_ir_config(data: Dictionary) -> void:
	var config := data.duplicate()
	if data.has("mode"):
		if data.mode not in ["top_down", "platformer", "first_person"]:
			push_error("Movement: unknown mode '%s'" % data.mode)
			return
		config.platformer = data.mode != "top_down"
	for key in ["speed", "jump", "gravity"]:
		if data.has(key):
			var value: Variant = data[key]
			if typeof(value) not in [TYPE_INT, TYPE_FLOAT] or not is_finite(value) or value < 0:
				push_error("Movement: %s must be a finite, non-negative number" % key)
				return
	if data.has("speed"):
		config.move_speed = data.speed
	if data.has("jump"):
		config.jump_velocity = -float(data.jump)
	super.apply_ir_config(config)


func _set_moving(moving: bool) -> void:
	if moving != _moving:
		_moving = moving
		module_motion_changed.emit(self, moving)


func _physics_process(delta: float) -> void:
	var start := global_position
	var was_on_floor := is_on_floor()
	if platformer_mode:
		# The core's side-view step uses project gravity. Integrate the module's px/s² here.
		velocity.x = Input.get_axis("move_left", "move_right") * move_speed if _input_enabled else 0.0
		if not was_on_floor:
			velocity.y += gravity * delta
		elif _input_enabled and (Input.is_action_just_pressed("jump") or Input.is_action_pressed("move_up")):
			velocity.y = jump_velocity
		move_and_slide()
	else:
		super._physics_process(delta)

	var displacement := global_position - start
	var moved := not displacement.is_zero_approx()
	# A blocked body can oscillate within the collision recovery margin at zero velocity.
	var recovery := (get_slide_collision_count() > 0 and velocity.is_zero_approx()
		and displacement.length() <= safe_margin)
	_set_moving(moved and not recovery)
	if moved:
		module_moved.emit(self, displacement)
	if platformer_mode and not was_on_floor and is_on_floor():
		module_landed.emit(self)
