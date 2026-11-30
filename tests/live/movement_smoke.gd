extends SceneTree

const Movement = preload("res://scripts/modules/movement.gd")

var player := Movement.new()
var moved := Vector2.ZERO
var landings := 0


func _initialize() -> void:
	run.call_deferred()


func _on_moved(body: CharacterBody2D, displacement: Vector2) -> void:
	assert(body == player and not displacement.is_zero_approx())
	moved += displacement


func _on_landed(body: CharacterBody2D) -> void:
	assert(body == player and body.is_on_floor())
	landings += 1


func add_box(body: CollisionObject2D, size: Vector2) -> void:
	var shape := RectangleShape2D.new()
	shape.size = size
	var collision := CollisionShape2D.new()
	collision.shape = shape
	body.add_child(collision)
	root.add_child(body)


func run() -> void:
	for action in ["move_left", "move_right", "move_up", "move_down", "jump"]:
		InputMap.add_action(action)
	var bus := Node.new()
	bus.name = "SignalBus"
	root.add_child(bus)
	var floor_body := StaticBody2D.new()
	floor_body.position.y = 40
	add_box(floor_body, Vector2(400, 10))
	add_box(player, Vector2(8, 8))
	bus.connect("module_moved", _on_moved)
	bus.connect("module_landed", _on_landed)

	var params: Dictionary = JSON.parse_string(
		FileAccess.get_file_as_string("res://scripts/modules/movement.json")
	).parameters
	assert(not player.platformer_mode and player.move_speed == params.speed.default)
	assert(-player.jump_velocity == params.jump.default and player.gravity == params.gravity.default)
	player.apply_ir_config({"mode": "top_down", "speed": 90})
	await physics_frame
	Input.action_press("move_right")
	Input.action_press("move_up")
	await physics_frame
	assert(moved.x > 0 and moved.y < 0 and moved.is_equal_approx(player.position))
	assert(is_equal_approx(player.velocity.length(), 90.0))
	Input.action_release("move_right")
	Input.action_release("move_up")
	var stop := moved
	await physics_frame
	assert(moved == stop and landings == 0)

	for mode in ["platformer", "first_person"]:
		player.apply_ir_config({"mode": "top_down"})
		assert(not player.platformer_mode)
		player.position = Vector2.ZERO
		player.velocity = Vector2.ZERO
		player.apply_ir_config({"mode": mode, "gravity": 600, "jump": 150})
		var previous_landings := landings
		# Let the physics engine refresh floor contact after repositioning.
		await physics_frame
		var falling_speed := player.velocity.y
		await physics_frame
		assert(is_equal_approx(player.velocity.y - falling_speed, 600.0 / Engine.physics_ticks_per_second))
		for tick in range(60):
			await physics_frame
		assert(player.is_on_floor() and landings == previous_landings + 1)
		Input.action_press("jump")
		# A simulated press is marked just-pressed on the next physics tick.
		await physics_frame
		await physics_frame
		assert(not player.is_on_floor() and is_equal_approx(player.velocity.y, -150.0))
		Input.action_release("jump")
		for tick in range(60):
			await physics_frame
		assert(player.is_on_floor() and landings == previous_landings + 2)

	print("movement smoke passed")
	quit()
