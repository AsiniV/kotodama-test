extends Node
## Resolve only interactions routed by the room's active input context.
const Interactable := preload("res://scripts/modules/interactable_3d.gd")
const TARGET := &"module_interact_target_3d"

@onready var _player := get_parent() as CharacterBody3D
@onready var _bus := get_node("/root/SignalBus")


func _ready() -> void:
	_bus.connect(&"module_mode_action_3d", _on_action)


func _on_action(_mode: String, action: String, _position: Vector2) -> void:
	if action != "interact":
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
		_bus.emit_signal(TARGET, nearest.owner_id, _player.get_meta("entity_id"))
