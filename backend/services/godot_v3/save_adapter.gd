extends RefCounted
## Only mutable values cross the save boundary. Rules, node paths and resource
## bindings always come from the trusted candidate. The journal keeps commit order.
const Extensions := preload("res://scripts/modules/extension_registry.gd")


static func capture(state: Dictionary, mode: String, paused: bool, cooldowns: Dictionary, goals: Dictionary) -> Dictionary:
	var health := {}
	var inventories := {}
	for id: String in state.entities:
		var entity: Dictionary = state.entities[id]
		if entity.has("health"):
			health[id] = entity.health
		if entity.has("inventory"):
			inventories[id] = entity.inventory
	var data := {
		"player_id": state.player_id, "mode_id": mode, "paused": paused,
		"zone_snapshot": state.zone_snapshot, "inactive_zones": state.inactive_zones,
		"health": health, "inventories": inventories, "flags": state.flags,
		"applied_operations": state.applied_operations, "cooldowns": cooldowns, "goals": goals,
	}
	if state.has("order"):
		data.order = {"status": state.order.status, "remaining_ms": state.order.remaining_ms,
			"worker_id": state.order.get("worker_id", "")}
	return data


static func _migrate_h07(old: Dictionary, seed: Dictionary, start: String) -> Dictionary:
	# The original single-zone token profile predates modes, timers and combat.
	if seed.has("order") or seed.has("resources") or not old.get("entities") is Dictionary \
			or not is_same(old.get("player_id"), seed.player_id) or not old.get("zone_snapshot") is Dictionary \
			or not old.get("applied_operations") is Dictionary or not old.get("flags") is Dictionary \
			or old.entities.size() != seed.entities.size():
		return {}
	for id: String in seed.entities:
		if not old.entities.get(id) is Dictionary or not is_same(old.entities[id].get("zone_id"), seed.entities[id].zone_id):
			return {}
	return {
		"player_id": seed.player_id, "mode_id": start, "paused": false,
		"zone_snapshot": old.zone_snapshot, "inactive_zones": {},
		"inventories": {seed.player_id: old.entities[seed.player_id].get("inventory")},
		"health": {}, "flags": old.flags, "applied_operations": old.applied_operations,
		"cooldowns": {}, "goals": {},
	}


static func _xyz(point: Variant) -> bool:
	if not point is Array or point.size() != 3:
		return false
	for value in point:
		if not value is float or not is_finite(value):
			return false
	return Vector3(point[0], point[1], point[2]).is_finite()


static func _positions(data: Dictionary, state: Dictionary, plan: Dictionary) -> bool:
	var active: Dictionary = data.zone_snapshot
	var zone = active.get("zone_id")
	if active.size() != 2 or not zone is String or not active.get("positions") is Dictionary or data.inactive_zones.has(zone):
		return false
	var start: String = state.zone_snapshot.zone_id
	var valid: bool = zone == start and data.mode_id == plan.start
	for source: String in plan.routes:
		for mode: String in plan.routes[source]:
			for edge: Dictionary in plan.routes[source][mode].values():
				if edge.get("zone", source) == zone and edge.target == data.mode_id and not is_same(edge.condition, false):
					valid = true
	if not valid or (zone != start and not ResourceLoader.exists(Extensions.zone_path(zone), "PackedScene")):
		return false
	var zones: Dictionary = data.inactive_zones.duplicate()
	zones[zone] = active.positions
	if not zones.has(start):
		return false
	state.entities[state.player_id].zone_id = zone
	for key: String in zones:
		var positions = zones[key]
		if not positions is Dictionary:
			return false
		var count := 0
		for id: String in state.entities:
			if state.entities[id].zone_id == key:
				count += 1
				if not _xyz(positions.get(id)):
					return false
				# Keep inactive views at Godot's Vector3 precision across JSON round trips.
				var xyz: Array = positions[id]
				var point := Vector3(xyz[0], xyz[1], xyz[2])
				positions[id] = [point.x, point.y, point.z]
		if count == 0 or count != positions.size():
			return false
	state.zone_snapshot = active
	state.inactive_zones = data.inactive_zones
	return true


static func decode(data: Dictionary, version: int, state: Dictionary, plan: Dictionary, replay: Callable) -> Dictionary:
	if version == 1:
		data = _migrate_h07(data, state, plan.start)
	for field in ["zone_snapshot", "inactive_zones", "health", "cooldowns", "goals", "applied_operations"]:
		if not data.get(field) is Dictionary:
			return {}
	if not is_same(data.get("player_id"), state.player_id) or not data.get("paused") is bool \
			or not plan.modes.has(data.get("mode_id")) or not _positions(data, state, plan):
		return {}
	for id: String in data.health:
		var entity: Dictionary = state.entities.get(id, {})
		var hp = data.health[id]
		if not entity.has("combat") or not hp is float or hp < 0 or hp > entity.health or hp != int(hp):
			return {}
		entity.health = int(hp)
	for id: String in data.cooldowns:
		var combat: Dictionary = state.entities.get(id, {}).get("combat", {})
		# Both attacks reserve the same timer. The weapon profile never comes from the save.
		var limit := maxf(combat.get("melee", {}).get("cooldown_ms", 0),
			combat.get("projectile", {}).get("cooldown_ms", 0))
		var seconds = data.cooldowns[id]
		if not seconds is float or seconds <= 0 or seconds > limit / 1000.0:
			return {}
	for id: String in data.goals:
		if not data.zone_snapshot.positions.has(id) or state.entities[id].get("brain") != "worker" \
				or not _xyz(data.goals[id]):
			return {}
	if not replay.call(data.applied_operations):
		return {}
	for id: String in state.entities:
		if (state.entities[id].get("health", 1) == 0) != state.applied_operations.has("defeat:" + id):
			return {}
	if state.has("order"):
		if not data.get("order") is Dictionary:
			return {}
		var ms = data.order.get("remaining_ms")
		var order: Dictionary = state.order
		if not ms is float or ms < 0 or ms > order.duration_ms:
			return {}
		if order.status == "requested" and ms != order.duration_ms:
			return {}
		if (order.status in ["ready", "served"]) != (ms == 0):
			return {}
		order.remaining_ms = ms
	# Compare the entire projection, including inventory balances and all reward causes.
	# Normalizing JSON also handles the int/float boundary of Godot 4.3.
	var rebuilt := capture(state, data.mode_id, data.paused, data.cooldowns, data.goals)
	if JSON.stringify(rebuilt, "", true, true) != JSON.stringify(data, "", true, true):
		return {}
	return data
