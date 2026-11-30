extends SceneTree

const Combat = preload("res://scripts/modules/combat.gd")

var player := Combat.new()
var enemy := Combat.new()
var events := []


func _initialize() -> void:
	run.call_deferred()


func run() -> void:
	for action in ["move_left", "move_right", "move_up", "move_down", "jump", "attack"]:
		InputMap.add_action(action)
	var bus := Node.new()
	bus.name = "SignalBus"
	root.add_child(bus)
	root.add_child(player)
	player.apply_ir_config({"max_health": 5, "damage": 3, "attack_range": 24, "attack_cooldown_s": 0.1})
	var ir: Dictionary = JSON.parse_string(FileAccess.get_file_as_string("res://golden.json"))
	var wisp: Dictionary
	for entity in ir.entities:
		if entity.id == "enemy_shadow_wisp":
			wisp = entity.components
	enemy.add_to_group("enemy")
	enemy.position.x = 200
	var config: Dictionary = wisp.combat.duplicate()
	config.merge(wisp.movement)
	config.max_health = 4
	enemy.apply_ir_config(config)
	root.add_child(enemy)
	assert(player.is_in_group("player") and not enemy.is_in_group("player"))
	assert(player.health == 5 and enemy.health == 4)
	assert(enemy.damage == 2 and enemy.move_speed == 40 and enemy.patrol_radius == 48)
	bus.connect("module_damaged", func(actor, amount, hp): events.append(["damage", actor, amount, hp]))
	bus.connect("module_died", func(actor): events.append(["death", actor]))

	# The player follows phase 7 input. The enemy patrols on both sides of spawn.
	await physics_frame
	Input.action_press("move_right")
	await physics_frame
	Input.action_release("move_right")
	assert(player.position.x > 0 and player.position.y == 0)
	var min_x := enemy.position.x
	var max_x := min_x
	for tick in range(230):
		await physics_frame
		min_x = minf(min_x, enemy.position.x)
		max_x = maxf(max_x, enemy.position.x)
	assert(is_equal_approx(min_x, 152) and is_equal_approx(max_x, 248))
	assert(enemy.position.x > min_x and enemy.position.y == 0 and events.is_empty())

	assert(not player.attack(enemy) and not player.attack(player))
	enemy.apply_ir_config({"behavior": "static"})
	enemy.position = player.position + Vector2(24, 0)
	var stop := enemy.position
	var press := InputEventAction.new()
	press.action = "attack"
	press.pressed = true
	root.push_input(press)
	assert(events == [["damage", enemy, 3, 1]])
	assert(not player.attack(enemy))
	for tick in range(10):
		await physics_frame
	assert(enemy.position == stop)
	assert(events == [["damage", enemy, 3, 1], ["damage", player, 2, 3]])
	assert(not enemy.attack(player))

	# The bot entrypoint delivers only the remaining HP on overkill, then one death.
	assert(player.attack(enemy))
	assert(events.slice(2) == [["damage", enemy, 1, 0], ["death", enemy]])
	enemy.take_damage(7)
	enemy.apply_ir_config({"max_health": 10})
	for tick in range(100):
		await physics_frame
	assert(enemy.health == 0 and not enemy.attack(player) and not player.attack(enemy))
	assert(events.size() == 4 and player.health == 3)
	player.take_damage(0)
	player.take_damage(-1)
	assert(events.size() == 4)
	player.take_damage(3)
	assert(events.slice(4) == [["damage", player, 3, 0], ["death", player]])
	print("combat smoke passed")
	quit()
