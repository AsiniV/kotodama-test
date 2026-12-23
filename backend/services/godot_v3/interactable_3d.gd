extends Area3D
## The owner is always the enclosing IR entity, never the controlled body.
signal module_interacted(entity_id: String)
signal module_token_granted(owner_id: String, actor_id: String, action: String, token_id: String, operation_id: String)

@export var radius: float
@export var action: String
@export var token_id: String
@export var one_shot := true

@onready var owner_id: String = get_parent().get_meta("entity_id")
var _grants := 0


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
	for channel in get_signal_list():
		if not String(channel.name).begins_with("module_"):
			continue
		if not bus.has_signal(channel.name):
			bus.add_user_signal(channel.name, channel.args)
		Signal(self, channel.name).connect(Signal(bus, channel.name).emit)
	if bus.has_signal(&"module_interact_target_3d"):
		bus.connect(&"module_interact_target_3d", _on_target)


func in_reach(player: CharacterBody3D) -> bool:
	# The capsule can touch the sphere while the player's origin is still outside.
	return can_process() and overlaps_body(player) \
		and global_position.distance_squared_to(player.global_position) <= radius * radius


func _on_target(target_id: String, actor_id: String) -> void:
	if target_id != owner_id or action != "grant_token" or (one_shot and _grants > 0):
		return
	var player := get_tree().get_first_node_in_group("player") as CharacterBody3D
	if player == null or actor_id != player.get_meta("entity_id") or not in_reach(player):
		return
	# Commit before either callback. WorldId cannot contain the separator.
	_grants += 1
	var operation_id := "%s:%s:%s:%d" % [action, owner_id, token_id, _grants]
	module_interacted.emit(owner_id)
	module_token_granted.emit(owner_id, actor_id, action, token_id, operation_id)
