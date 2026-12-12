class_name CombatActor
extends "res://scripts/modules/movement.gd"
## Attach to a CharacterBody2D. Enemy bodies belong to the "enemy" group before _ready.

signal module_attacked(actor: CharacterBody2D)
signal module_damaged(actor: CharacterBody2D, amount: int, health: int)
signal module_died(actor: CharacterBody2D)

@export var max_health: int = 100
@export var damage: int = 1
@export var attack_range: float = 32.0
@export var attack_cooldown_s: float = 1.0
@export var behavior: String = "static"
@export var patrol_radius: float = 0.0

var health: int
var _cooldown_left := 0.0
var _patrol_origin_x: float
var _patrol_direction := 1


func _ready() -> void:
	health = max_health
	if is_in_group("enemy"):
		_patrol_origin_x = global_position.x
	else:
		super._ready()

	var bus := get_node_or_null("/root/SignalBus")
	if bus == null:
		push_warning("Combat: SignalBus is unavailable")
		return
	for channel in get_signal_list():
		if channel.name not in [&"module_attacked", &"module_damaged", &"module_died"]:
			continue
		if not bus.has_signal(channel.name):
			bus.add_user_signal(channel.name, channel.args)
		Signal(self, channel.name).connect(Signal(bus, channel.name).emit)


## Pass the flat movement and combat parameters. JSON numbers can arrive as floats.
func apply_ir_config(data: Dictionary) -> void:
	if data.has("behavior") and not data.behavior is String:
		push_error("Combat: behavior must be a string")
		return
	for key in ["max_health", "damage", "attack_range", "attack_cooldown_s", "patrol_radius"]:
		if not data.has(key):
			continue
		var value: Variant = data[key]
		if typeof(value) not in [TYPE_INT, TYPE_FLOAT] or not is_finite(value) or value < 0:
			push_error("Combat: %s must be a finite, non-negative number" % key)
			return
		if key in ["max_health", "damage"] and value != floor(value):
			push_error("Combat: %s must be an integer" % key)
			return
		if key in ["max_health", "attack_cooldown_s"] and value == 0:
			push_error("Combat: %s must be positive" % key)
			return

	super.apply_ir_config(data)
	if data.has("max_health"):
		var new_max := int(data.max_health)
		health = new_max if health == max_health else mini(health, new_max)
		max_health = new_max
	damage = data.get("damage", damage)
	attack_range = data.get("attack_range", attack_range)
	attack_cooldown_s = data.get("attack_cooldown_s", attack_cooldown_s)
	behavior = data.get("behavior", behavior)
	patrol_radius = data.get("patrol_radius", patrol_radius)


func take_damage(amount: int) -> void:
	if amount <= 0 or health <= 0:
		return
	var applied := mini(amount, health)
	health -= applied
	var died := health == 0
	if died:
		set_physics_process(false)
		set_process_unhandled_input(false)
		velocity = Vector2.ZERO
		_set_moving(false)
	module_damaged.emit(self, applied, health)
	if died:
		module_died.emit(self)


## The bot and the player's attack input use the same range and cooldown checks.
func attack(target: Node2D) -> bool:
	if health <= 0 or damage <= 0 or _cooldown_left > 0.0:
		return false
	if not is_instance_valid(target) or not target is CombatActor or target.health <= 0:
		return false
	if target.is_in_group("enemy") == is_in_group("enemy"):
		return false
	if global_position.distance_to(target.global_position) > attack_range:
		return false
	_cooldown_left = attack_cooldown_s
	module_attacked.emit(self)
	target.take_damage(damage)
	return true


func _attack_nearest(group: StringName) -> bool:
	var nearest: CombatActor
	var nearest_distance := INF
	for actor in get_tree().get_nodes_in_group(group):
		if actor is CombatActor and actor.health > 0:
			var distance := global_position.distance_squared_to(actor.global_position)
			if distance < nearest_distance:
				nearest = actor
				nearest_distance = distance
	return attack(nearest)


func _unhandled_input(event: InputEvent) -> void:
	if not is_in_group("enemy") and _input_enabled and event.is_action_pressed("attack"):
		if _attack_nearest(&"enemy"):
			get_viewport().set_input_as_handled()


func _physics_process(delta: float) -> void:
	_cooldown_left = maxf(0.0, _cooldown_left - delta)
	if not is_in_group("enemy"):
		super._physics_process(delta)
		return
	if behavior == "patrol" and patrol_radius > 0.0 and move_speed > 0.0:
		var endpoint := _patrol_origin_x + _patrol_direction * patrol_radius
		var next_x := move_toward(global_position.x, endpoint, move_speed * delta)
		var collision := move_and_collide(Vector2(next_x - global_position.x, 0))
		if collision or next_x == endpoint:
			_patrol_direction *= -1
	if _cooldown_left == 0.0 and damage > 0:
		_attack_nearest(&"player")
