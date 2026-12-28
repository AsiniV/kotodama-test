extends Label
## The customer request and the next step follow the session across zone changes.


func _ready() -> void:
	get_node("/root/SignalBus").connect(&"module_order_3d", _refresh)


func _amounts(bundle: Dictionary) -> String:
	var parts := PackedStringArray()
	for id: String in bundle:
		parts.append("%d %s" % [bundle[id], id])
	return " + ".join(parts)


func _refresh(order: Dictionary, paused: bool, feedback: String) -> void:
	var price := _amounts(order.payment)
	var title := "Order %s    ·    %s wants %s    ·    %s" % [
		order.order_id, order.customer_id, order.product_id, price,
	]
	var step: String
	match order.status:
		"requested":
			step = "E at %s    ·    Cook with %s" % [order.station_id, _amounts(order.ingredients)]
		"cooking":
			step = "%s at %s    ·    %d s" % [
				"Paused" if paused else "Cooking", order.station_id, ceili(order.remaining_ms / 1000.0),
			]
		"ready":
			step = "Ready    ·    E at %s to serve %s" % [order.customer_id, order.product_id]
		"served":
			title = "Order %s    ·    %s served" % [order.order_id, order.product_id]
			step = "Paid    +%s" % price
	if order.has("worker_id") and order.status in ["requested", "cooking"]:
		if order.get("worker_lost", false):
			step = "Unavailable    ·    %s has fallen" % order.worker_id
		else:
			step += "    ·    Right click to send %s" % order.worker_id
	text = title + "\n" + (feedback + "    ·    " if feedback else "") + step
