extends Node3D
## Player grip in the one-room model set. The one-shot flag belongs to the original body.
@export var tool_id: String
@export var reward_id: String

@onready var player := get_parent() as CharacterBody3D


func _ready() -> void:
	var bus := get_node("/root/SignalBus")
	bus.connect(&"module_token_granted", _on_grant)
	bus.connect(&"module_level_loaded", _restore)


func _restore(_zone: String) -> void:
	var bus := get_node("/root/SignalBus")
	for id: String in [tool_id, reward_id]:
		var flag := {}
		bus.emit_signal(&"module_check_flag_3d", id, flag)
		if flag.value:
			# Wait until all siblings have entered the tree before moving their visuals.
			_collect.call_deferred(id)


func _on_grant(id: String, actor: String, _action: String, _token: String, _operation: String) -> void:
	if actor == player.get_meta("entity_id") and id in [tool_id, reward_id]:
		_collect(id)


func _collect(id: String) -> void:
	var body := player.get_parent().get_node_or_null("Entity_" + id) as Node3D
	if body == null:
		return
	body.get_node("Collision").set_deferred("disabled", true)
	body.get_node("Interactable").set_deferred("monitoring", false)
	if id == tool_id:
		# Keep the imported mesh, grip pivot and original owner. Never attach a second physics body.
		var visual := body.get_node_or_null("Visual")
		if visual != null:
			if has_node("Visual"):
				visual.queue_free()
			else:
				visual.reparent(self, false)
	else:
		body.hide()
