extends Label
## Count distinct grants for this scene, including repeatable actions.
var _received := {}


func _ready() -> void:
	get_node("/root/SignalBus").connect(&"module_token_granted", _on_grant)
	_refresh()


func _on_grant(_owner_id: String, _actor_id: String, _action: String, _token_id: String, operation_id: String) -> void:
	_received[operation_id] = true
	_refresh()


func _refresh() -> void:
	text = "Tokens: %d" % _received.size()
