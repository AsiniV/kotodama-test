extends Area3D
## The owner is always the enclosing IR entity, never the controlled body.
signal module_interacted(entity_id: String)
signal module_token_granted(owner_id: String, actor_id: String, action: String, token_id: String, operation_id: String)

@export var radius: float
@export var action: String
@export var token_id: String
@export var one_shot := true

@onready var owner_id: String = get_parent().get_meta("entity_id")


func _ready() -> void:
	# Prop dimensions must not stretch the interaction sphere.
	set_disable_scale(true)
	collision_layer = 0
	monitorable = false
	var sphere := SphereShape3D.new()
	sphere.radius = radius
	var collider := CollisionShape3D.new()
	collider.shape = sphere
	add_child(collider)
	add_to_group("interactable_3d")

	var bus := get_node("/root/SignalBus")
	if not bus.has_signal(&"module_interacted"):
		bus.add_user_signal(&"module_interacted", [{"name": "entity_id", "type": TYPE_STRING}])
	module_interacted.connect(Signal(bus, &"module_interacted").emit)
	if action == "exchange":
		bus.connect(&"module_exchanged_3d", _on_action)
	elif action in ["cook", "serve"]:
		bus.connect(&"module_order_action_3d", _on_action)
	else:
		bus.connect(&"module_token_granted", _on_grant)


func in_reach(player: CharacterBody3D) -> bool:
	# The capsule can touch the sphere while the player's origin is still outside.
	return can_process() and overlaps_body(player) \
		and global_position.distance_squared_to(player.global_position) <= radius * radius


func _on_action(target_id: String, _actor_id: String, _operation_id: String) -> void:
	if target_id == owner_id:
		module_interacted.emit(owner_id)


func _on_grant(target_id: String, actor_id: String, granted_action: String, token: String, operation_id: String) -> void:
	if target_id != owner_id:
		return
	module_interacted.emit(owner_id)
	module_token_granted.emit(owner_id, actor_id, granted_action, token, operation_id)
