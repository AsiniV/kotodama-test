extends Label
## A disposable view. Balances, including zeroes, always come from WorldState.


func _ready() -> void:
	get_node("/root/SignalBus").connect(&"module_inventory_3d", _refresh)


func _refresh(resources: Dictionary, inventory: Dictionary) -> void:
	var wallet := PackedStringArray()
	var items := PackedStringArray()
	for id: String in resources:
		var entry := "%s  %d" % [id, inventory.get(id, 0)]
		if resources[id] == "currency":
			wallet.append(entry)
		else:
			items.append(entry)
	var lines := PackedStringArray()
	if not wallet.is_empty():
		lines.append("Wallet     " + "    ·    ".join(wallet))
	if not items.is_empty():
		lines.append("Inventory     " + "    ·    ".join(items))
	text = "\n".join(lines)
