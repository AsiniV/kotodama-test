extends Node
## One arbiter per controlled body. Only direct modes allowing interact get this node.
const Interactable := preload("res://scripts/modules/interactable_3d.gd")
const TARGET := &"module_interact_target_3d"

@onready var _player := get_parent() as CharacterBody3D
@onready var _bus := get_node("/root/SignalBus")


func _ready() -> void:
	if not _bus.has_signal(TARGET):
		_bus.add_user_signal(TARGET, [
			{"name": "owner_id", "type": TYPE_STRING},
			{"name": "actor_id", "type": TYPE_STRING},
		])


func _unhandled_input(event: InputEvent) -> void:
	if not event.is_action_pressed("interact"):
		return
	var nearest: Interactable
	var best := INF
	for area: Interactable in get_tree().get_nodes_in_group("interactable_3d"):
		if not area.in_reach(_player):
			continue
		var distance := area.global_position.distance_squared_to(_player.global_position)
		if nearest == null or distance < best or (distance == best and area.owner_id < nearest.owner_id):
			nearest = area
			best = distance
	if nearest != null:
		# A spent one-shot keeps focus. Repeated presses cannot cascade to its neighbors.
		get_viewport().set_input_as_handled()
		_bus.emit_signal(TARGET, nearest.owner_id, _player.get_meta("entity_id"))
