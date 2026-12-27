extends Label
## Session inventory is authoritative, including when this HUD is rebuilt.


func _ready() -> void:
	get_node("/root/SignalBus").connect(&"module_token_count_3d", _refresh)


func _refresh(count: int) -> void:
	text = "Tokens: %d" % count
	print(text)
