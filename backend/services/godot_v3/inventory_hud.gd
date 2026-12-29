extends Label
## A disposable view. Balances, including zeroes, always come from WorldState.
const Extensions := preload("res://scripts/modules/extension_registry.gd")
var _names := {}
var _balances := ""


func _ready() -> void:
	_names = Extensions._read().get("resource_names", {})
	get_node("/root/SignalBus").connect(&"module_inventory_3d", _refresh)
	get_node("/root/SignalBus").connect(&"module_rewards_3d", _rewards)


func _refresh(resources: Dictionary, inventory: Dictionary) -> void:
	var wallet := PackedStringArray()
	var items := PackedStringArray()
	for id: String in resources:
		var entry := "%s  %d" % [_names.get(id, id), inventory.get(id, 0)]
		if resources[id] == "currency":
			wallet.append(entry)
		else:
			items.append(entry)
	var lines := PackedStringArray()
	if not wallet.is_empty():
		lines.append("Wallet     " + "    ·    ".join(wallet))
	if not items.is_empty():
		lines.append("Inventory     " + "    ·    ".join(items))
	_balances = "\n".join(lines)
	text = _balances


func _amounts(bundle: Dictionary) -> String:
	var parts := PackedStringArray()
	for id: String in bundle:
		parts.append("%d %s" % [bundle[id], id])
	return " + ".join(parts)


func _rewards(damage: int, offers: Dictionary, feedback: String) -> void:
	var lines := PackedStringArray([_balances, "Attack  %d" % damage])
	if not feedback.is_empty():
		lines[1] += "    ·    " + feedback
	for id: String in offers:
		var offer: Dictionary = offers[id]
		var status := "E" if offer.available else "Locked"
		if not offer.available and not offer.loot_id.is_empty():
			lines.append("Locked    %s    ·    Find %s" % [id, offer.loot_id])
		elif offer.has("recipe"):
			if not offer.local:
				lines.append("Return to %s with %s" % [offer.home, offer.loot_id])
			else:
				var use := "Served" if offer.used else "E at %s with %s" % [id, _amounts(offer.price)]
				lines.append("Recipe unlocked    %s    ·    %s" % [offer.recipe, use])
		elif not offer.used:
			lines.append("%s    %s    ·    %s → %s" % [status, id, _amounts(offer.price), _amounts(offer.grant)])
	text = "\n".join(lines)
