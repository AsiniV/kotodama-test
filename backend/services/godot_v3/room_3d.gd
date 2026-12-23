extends Node3D
## The generated path points to the one controlled body, even when other actors exist.
@export_node_path("CharacterBody3D") var player_path: NodePath


func _ready() -> void:
	var player := get_node(player_path) as CharacterBody3D
	var bus := get_node("/root/SignalBus")
	bus.emit_signal("module_level_loaded", player.get_parent().get_meta("zone_id"))
