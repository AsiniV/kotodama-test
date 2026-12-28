extends Label3D
## A disposable combat view on the existing body. Only the player consumes H08 input.

@export var compact := false

@onready var _body := get_parent() as CharacterBody3D
@onready var _id: String = _body.get_meta("entity_id")
@onready var _bus := get_node("/root/SignalBus")


func _ready() -> void:
	var area := _body.get_node_or_null("Melee") as Area3D
	if area != null:
		area.set_disable_scale(true)
	if _body.is_in_group("player"):
		_bus.connect(&"module_mode_action_3d", _on_action)
	_bus.connect(&"module_damaged_3d", _on_damage)
	_refresh()


func _on_action(_mode: String, action: String, _position: Vector2) -> void:
	if action == "attack":
		_bus.emit_signal(&"module_request_melee_3d", _id)


func _on_damage(target: String, _actor: String, _damage: int, _health: int) -> void:
	if target == _id:
		_refresh()


func _refresh() -> void:
	var stats := {}
	_bus.emit_signal(&"module_read_combat_3d", _id, stats)
	var hp := "%d/%d" % [stats.health, stats.max_health]
	if compact:
		text = hp if _body.is_in_group("player") else "%s  %s" % [_id, hp]
	else:
		text = "%s [%s]  %s" % [_id, stats.team, hp]
	if stats.health == 0:
		# H09 needs the ID and position even after defeat. Retire only the physical view.
		_body.hide()
		_body.process_mode = Node.PROCESS_MODE_DISABLED
		_body.get_node("Collision").disabled = true
