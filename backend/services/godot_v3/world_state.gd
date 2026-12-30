extends Node
## One v3 autoload per game session. Only the room knows about live views.
const Extensions := preload("res://scripts/modules/extension_registry.gd")
const VERSION := 1
const MODULE_API_VERSION := "1.0"
const SaveStore := preload("res://scripts/modules/save_3d.gd")
const Adapter := preload("res://scripts/modules/save_adapter.gd")
const MAX_QUANTITY := 2_147_483_647
const SHOT_CAPACITY := 4

# Private v3 notification. The public H38 events keep their original signatures.
signal module_operation_committed_3d(receipt: Dictionary)
signal module_command_3d(request: Dictionary, result: Dictionary)
signal module_restore_position_3d(zone_id: String, entity_id: String, result: Dictionary)
signal module_record_position_3d(zone_id: String, entity_id: String, position: Vector3)
signal module_position_recorded_3d(zone_id: String, entity_id: String)
signal module_interact_target_3d(owner_id: String, actor_id: String)
signal module_check_interaction_3d(owner_id: String, actor_id: String, result: Dictionary)
signal module_token_granted(owner_id: String, actor_id: String, action: String, token_id: String, operation_id: String)
signal module_token_count_3d(count: int)
signal module_exchanged_3d(owner_id: String, actor_id: String, operation_id: String)
signal module_inventory_3d(resources: Dictionary, inventory: Dictionary)
signal module_build_3d(point: Vector3, turn: int, commit: bool, result: Dictionary)
signal module_edit_build_3d(action: String, id: String, point: Vector3, turn: int, commit: bool, result: Dictionary)
signal module_install_build_3d(record: Dictionary, mesh: NavigationMesh, result: Dictionary)
signal module_check_build_3d(zone: String, center: Vector3, turn: int, result: Dictionary)
signal module_built_3d(record: Dictionary)
signal module_read_build_3d(result: Dictionary)
signal module_restore_builds_3d(zone: Node3D)
signal module_rewards_3d(damage: int, offers: Dictionary, feedback: String)
signal module_order_3d(order: Dictionary, paused: bool, feedback: String)
signal module_order_action_3d(owner_id: String, actor_id: String, operation_id: String)
signal module_commit_zone_3d(source: String, target: String, leaving: Dictionary, entering: Dictionary, result: Dictionary)
signal module_check_flag_3d(flag: String, result: Dictionary)
signal module_check_resource_3d(resource_id: String, quantity: int, result: Dictionary)
signal module_read_combat_3d(entity_id: String, result: Dictionary)
signal module_request_melee_3d(actor_id: String)
signal module_check_shot_3d(result: Dictionary)
signal module_request_shot_3d(actor_id: String, result: Dictionary)
signal module_finish_shot_3d(ticket: int, target_id: String)
signal module_check_melee_3d(actor_id: String, result: Dictionary)
signal module_melee_started_3d(view: int, target_id: String)
signal module_melee_contact_3d(actor_id: String, view: int, result: Dictionary)
signal module_melee_finished_3d(actor_id: String, view: int)
signal module_cancel_melee_3d(view: int)
signal module_target_position_3d(target_id: String, result: Dictionary)
signal module_damaged_3d(target_id: String, actor_id: String, damage: int, health: int)
signal module_defeated_3d(target_id: String, actor_id: String, operation_id: String)
signal module_brain_context_3d(body: CharacterBody3D, station_id: String, result: Dictionary)
signal module_check_work_3d(worker_id: String, result: Dictionary)

signal module_mode_changed_3d(previous: String, current: String)
signal module_session_3d(result: Dictionary)
signal module_snapshot_3d(positions: Dictionary, goals: Dictionary)
signal module_save_notice_3d(message: String)

var _store := SaveStore.new()
var _mode := ""
var _resume := {}
var _elapsed := 0.0
var _installed := false
var _state: Dictionary
var _module_api: Dictionary
var _shots := {} # Live tickets only. Never persist projectiles or reuse a ticket with its pool slot.
var _next_ticket := 0
var _recovering := {}
var _swings := {} # Live view reservations only. Never replay a wind-up from a save.
var _order_paused := false
var _offers := {}
var _building := false
var _serial := 0


func _enter_tree() -> void:
	_state = JSON.parse_string(FileAccess.get_file_as_string("res://data/world_3d.json"))
	Extensions.seed(_state)
	_module_api = _state.module_api
	_state.erase("module_api")
	_state.version = VERSION
	_state.flags = {}
	_state.inactive_zones = {}
	_state.applied_operations = {}
	var player: Dictionary = _state.entities[_state.player_id]
	if not player.has("inventory"):
		player.inventory = {}
	if _state.has("build"):
		if not _decode_amounts(_state.build.price):
			push_error("Invalid construction price")
			return
		_state.placements = {}
	for id: String in _state.entities:
		var entity: Dictionary = _state.entities[id]
		if entity.has("combat"):
			entity.health = int(entity.combat.max_health)
		if entity.has("inventory") and not _decode_amounts(entity.inventory):
			push_error("Invalid initial inventory")
			return
		if entity.has("exchange"):
			var rule: Dictionary = entity.exchange
			if not _state.entities.has(rule.source_id) or not _state.entities.has(rule.recipient_id) \
					or rule.price.is_empty() or rule.grant.is_empty() \
					or not _decode_amounts(rule.price) or not _decode_amounts(rule.grant):
				push_error("Invalid exchange terms")
				return
			if rule.has("requires"):
				_offers[id] = rule
	if _state.has("order"):
		var order: Dictionary = _state.order
		if not _decode_amounts(order.ingredients) or not _decode_amounts(order.payment):
			push_error("Invalid order terms")
			return
		if order.has("follow_up") and not _decode_amounts(order.follow_up.payment):
			push_error("Invalid follow-up payment")
			return
		order.status = "requested"
		order.remaining_ms = order.duration_ms

	# Restore before the main scene enters the tree, including cold Web starts.
	var registry := Extensions._read()
	_resume = _store.open(_state.world_id, _save, _decode_save, registry.get("save_revision", ""), registry.get("parents", []))
	_mode = _resume.get("mode_id", "")
	var bus := get_node("/root/SignalBus")
	for channel in get_signal_list():
		if String(channel.name).begins_with("module_") and not bus.has_signal(channel.name):
			bus.add_user_signal(channel.name, channel.args)
	bus.connect(&"module_command_3d", _module_command)
	bus.connect(&"module_session_3d", _session)
	if _state.has("build"):
		bus.connect(&"module_build_3d", _build)
		bus.connect(&"module_read_build_3d", _read_build)
		bus.connect(&"module_edit_build_3d", _edit_build)
	bus.connect(&"module_mode_changed_3d", _mode_changed)
	bus.connect(&"module_restore_position_3d", _restore_position)
	bus.connect(&"module_commit_zone_3d", _commit_zone)
	bus.connect(&"module_record_position_3d", _record_position)
	bus.connect(&"module_interact_target_3d", _request_interaction)
	bus.connect(&"module_level_loaded", _publish_inventory)
	bus.connect(&"module_check_flag_3d", _check_flag)
	bus.connect(&"module_check_resource_3d", _check_resource)
	bus.connect(&"module_read_combat_3d", _read_combat)
	bus.connect(&"module_request_melee_3d", _melee)
	if player.get("combat", {}).has("projectile"):
		bus.connect(&"module_request_shot_3d", _request_shot)
		bus.connect(&"module_finish_shot_3d", _finish_shot)
	bus.connect(&"module_melee_contact_3d", _contact)
	bus.connect(&"module_melee_finished_3d", _finish_melee)
	bus.connect(&"module_level_loaded", _loaded)


func _ready() -> void:
	var machine := get_node("/root/StateMachine")
	machine.start_game()
	if _state.entities[_state.player_id].get("health", 1) == 0:
		machine.game_over("defeat")
	elif _resume.get("paused", false):
		machine.pause_game()
	for id: String in _resume.get("cooldowns", {}):
		_cooldown(id, _resume.cooldowns[id])
	set_physics_process(_state.has("order") and _state.order.status == "cooking")
	machine.state_changed.connect(func(_old, _new): _save())


# Only this envelope is public to extensions. Never look up a method or signal by input.
func _module_command(request: Dictionary, result: Dictionary) -> void:
	result.clear()
	result.accepted = false
	if _module_api.api_version != MODULE_API_VERSION or not is_same(request.get("api_version"), MODULE_API_VERSION):
		result.error = "api_version"
		return
	var action = request.get("action")
	if not action is String or not _module_api.commands.has(action):
		result.error = "action"
		return
	for key in request:
		if key not in ["api_version", "action", "params"]:
			result.error = "commands.%s.%s" % [action, key]
			return
	if not request.get("params") is Dictionary:
		result.error = "commands." + action + ".params"
		return
	var params: Dictionary = request.params
	var fields: Dictionary = _module_api.commands[action]
	for key in params:
		if not key is String or not fields.has(key):
			result.error = "commands.%s.params.%s" % [action, key]
			return
	for key: String in fields:
		var id = params.get(key)
		if not id is String or not _state.entities.has(id) or (fields[key] == "PlayerId" and id != _state.player_id):
			result.error = "commands.%s.params.%s" % [action, key]
			return

	match action:
		"interact":
			result.accepted = _request_interaction(params.owner_id, params.actor_id)
		"attack":
			result.accepted = _melee(params.actor_id)
	if not result.accepted:
		result.error = "commands.%s.requires" % action


func _session(result: Dictionary) -> void:
	result.zone = _state.zone_snapshot.zone_id
	result.mode = _mode
	result.message = _store.message
	result.goals = _resume.get("goals", {}).duplicate(true)
	result.resuming = not _resume.is_empty()


func _mode_changed(_previous: String, current: String) -> void:
	_shots.clear()
	_mode = current
	_save()


func _loaded(zone_id: String) -> void:
	if zone_id != _state.zone_snapshot.zone_id:
		return
	if not _installed:
		_installed = true
		print("Local save: ", _store.status)
		_resume.clear()
	_save()


func _process(delta: float) -> void:
	_elapsed += delta
	if _elapsed >= 0.25:
		_elapsed = 0.0
		_save()


func _notification(what: int) -> void:
	if what in [NOTIFICATION_WM_CLOSE_REQUEST, NOTIFICATION_APPLICATION_FOCUS_OUT, NOTIFICATION_APPLICATION_PAUSED]:
		_save()


func _save() -> void:
	if not _installed or _mode.is_empty() or not is_inside_tree():
		return
	var positions := {}
	var goals := {}
	var bus := get_node("/root/SignalBus")
	bus.emit_signal(&"module_snapshot_3d", positions, goals)
	var zone: Dictionary = _state.zone_snapshot
	if positions.size() != zone.positions.size() or not positions.has_all(zone.positions.keys()):
		return
	for id: String in goals.keys():
		if not positions.has(id):
			goals.erase(id)
	var cooldowns := {}
	for id: String in _recovering:
		cooldowns[id] = _recovering[id].time_left
	var paused: bool = get_node("/root/StateMachine").is_game_paused()
	var data := Adapter.capture(_state, _mode, paused, cooldowns, goals)
	data.zone_snapshot = {"zone_id": zone.zone_id, "positions": positions}
	var before := _store.message
	_store.save(data)
	if before != _store.message:
		bus.emit_signal(&"module_save_notice_3d", _store.message)


func _decode_save(data: Dictionary, version: int) -> Dictionary:
	# Synchronous bootstrap only. No views, timers or notifications until acceptance.
	var seed := _state
	_state = seed.duplicate(true)
	var plan: Dictionary = Extensions.modes()
	if version == 2:
		Extensions.migrate(data)
	var restored := Adapter.decode(data, version, _state, plan, _replay)
	if restored.is_empty():
		_state = seed
	return restored


func _replay(journal: Dictionary) -> bool:
	# Derive balances, flags, counters and permanent damage from committed facts.
	# Rewards are regenerated by their cause and checked by the adapter, never executed from disk.
	var player: String = _state.player_id
	for key: String in journal:
		var record = journal[key]
		if not record is Dictionary or not record.get("action") is String:
			return false
		if key.begins_with("reward:"):
			if not _state.applied_operations.has(key):
				return false
			continue
		if record.action in ["build", "move_build", "remove_build"]:
			if not _state.has("build") or not record.get("instance_id") is String \
					or not record.get("x") is float or not record.get("z") is float \
					or not record.get("turn") is float or record.turn not in [0.0, 1.0, 2.0, 3.0]:
				return false
			# Replay in commit order. Never accept a balance or refund amount from disk.
			var point := Vector3(record.x, 0, record.z)
			var id: String = "" if record.action == "build" else record.instance_id
			if _change_build(record.action, id, point, int(record.turn), true, false).get("operation_id") != key:
				return false
			continue
		var owner_id = record.get("owner_id")
		var actor_id = record.get("actor_id")
		if not _state.entities.has(owner_id) or not _state.entities.has(actor_id):
			return false
		var owner: Dictionary = _state.entities[owner_id]
		if record.action != "defeat" and actor_id != player:
			return false
		match record.action:
			"grant_token":
				if not owner.has("interactable") or _state.flags.has(owner_id) or key != _operation_id(owner_id, owner):
					return false
				_grant(key, owner_id, owner)
			"exchange":
				var n = record.get("quantity")
				if not owner.has("exchange") or key != _exchange_id(owner_id, owner) \
						or not n is float or n < 1 or n > MAX_QUANTITY or n != int(n) \
						or not _exchange(key, owner_id, owner, int(n), false):
					return false
			"cooking", "ready", "served":
				if not _state.has("order"):
					return false
				var order: Dictionary = _state.order
				var next := {"requested": "cooking", "cooking": "ready", "ready": "served"}
				if order.has("follow_up"):
					next.served = "cooking"
				if next.get(order.status) != record.action:
					return false
				var expected: String = order.customer_id if record.action == "served" else order.station_id
				var staged: Dictionary = _state.entities[player].inventory.duplicate()
				if owner_id != expected or not _stage_order(record.action, staged).is_empty():
					return false
				_record_order(record.action, owner_id, staged)
			"defeat":
				var actor: Dictionary = _state.entities[actor_id]
				if not actor.get("combat", {}).has("melee") or owner.get("health", 1) != 0 \
						or owner.combat.team == actor.combat.team or key != "defeat:" + owner_id:
					return false
				_defeat(owner_id, actor_id)
			_:
				return false
	return true


func _decode_amounts(bundle: Dictionary) -> bool:
	# Godot 4.3 reads JSON numbers as floats. Convert once, only after an exact check.
	for id: String in bundle:
		var amount = bundle[id]
		if not _state.resources.has(id) or not (amount is float or amount is int) \
				or amount < 1 or amount > MAX_QUANTITY or amount != int(amount):
			return false
		bundle[id] = int(amount)
	return true


func _check_flag(flag: String, result: Dictionary) -> void:
	# A physical build gate follows the current placement, including after H19 replay.
	if _state.get("order", {}).has("after_visit") and flag == _state.build.object_id:
		result.value = not _state.placements.is_empty()
		return
	result.value = _state.flags.get(flag, false)


func _check_resource(resource_id: String, quantity: int, result: Dictionary) -> void:
	var stock: Dictionary = _state.entities[_state.player_id].inventory
	result.value = quantity > 0 and stock.get(resource_id, 0) >= quantity


func serialize() -> Dictionary:
	return _state.duplicate(true)


func _read_combat(entity_id: String, result: Dictionary) -> void:
	var entity: Dictionary = _state.entities.get(entity_id, {})
	if entity.has("combat"):
		result.health = entity.health
		result.team = entity.combat.team
		result.max_health = int(entity.combat.max_health)
		if entity.combat.has("projectile"):
			result.shot_capacity = SHOT_CAPACITY


func _request_shot(actor_id: String, result: Dictionary) -> void:
	result.clear()
	if actor_id != _state.player_id or _recovering.has(actor_id) or _swings.has(actor_id):
		return
	var actor: Dictionary = _state.entities[actor_id]
	if actor.health <= 0 or actor.zone_id != _state.zone_snapshot.zone_id or _shots.size() >= SHOT_CAPACITY:
		return
	get_node("/root/SignalBus").emit_signal(&"module_check_shot_3d", result)
	if not result.has("direction"):
		return
	var weapon: Dictionary = actor.combat.projectile
	# Even a miss spends the shared attack cooldown. A later impact must not restart it.
	_cooldown(actor_id, weapon.cooldown_ms / 1000.0)
	_next_ticket += 1
	_shots[_next_ticket] = actor_id
	result.ticket = _next_ticket
	result.speed = weapon.speed_mps
	result.lifetime = weapon.lifetime_ms / 1000.0


func _finish_shot(ticket: int, target_id: String) -> void:
	var actor_id: String = _shots.get(ticket, "")
	if not _shots.erase(ticket) or target_id.is_empty():
		return
	var actor: Dictionary = _state.entities[actor_id]
	var target: Dictionary = _state.entities.get(target_id, {})
	if actor.health <= 0 or actor.zone_id != _state.zone_snapshot.zone_id or target.get("health", 0) <= 0 \
			or target.zone_id != actor.zone_id or target.combat.team == actor.combat.team:
		return
	_damage(actor_id, target_id, int(actor.combat.projectile.damage))


func _melee(actor_id: String) -> bool:
	if _swings.has(actor_id):
		return false # H17 requests on every tick in range, including recovery.
	var check := {}
	var target := _melee_target(actor_id, check)
	if target.is_empty():
		return false
	if not check.has("view"):
		_strike(actor_id, target) # Original H15 timing for bodies without a rig.
		return true
	_swings[actor_id] = {"view": check.view, "target": target, "victim": check.views[target]}
	get_node("/root/SignalBus").emit_signal(&"module_melee_started_3d", check.view, target)
	return true


func _finish_melee(actor_id: String, view: int) -> void:
	if _swings.get(actor_id, {}).get("view") == view:
		_swings.erase(actor_id)


func _contact(actor_id: String, view: int, result: Dictionary) -> void:
	var swing: Dictionary = _swings.get(actor_id, {})
	if swing.get("view") != view or swing.has("spent"):
		return
	# Re-query the live registry, input mode and H17 lock. A new body with
	# the same world ID, or a closer bystander, cannot inherit this strike.
	var check := {}
	var target := _melee_target(actor_id, check, swing.target)
	if target.is_empty() or check.get("contact") != view or check.get("view") != view \
			or check.views[target] != swing.victim:
		return
	swing.spent = true
	result.hit = true
	_strike(actor_id, target)


func _melee_target(actor_id: String, check: Dictionary, locked := "") -> String:
	var actor: Dictionary = _state.entities.get(actor_id, {})
	if actor.get("health", 0) <= 0 or actor.zone_id != _state.zone_snapshot.zone_id or _recovering.has(actor_id):
		return ""
	var rule: Dictionary = actor.combat.get("melee", {})
	if rule.is_empty():
		return ""
	var bus := get_node("/root/SignalBus")
	bus.emit_signal(&"module_check_melee_3d", actor_id, check)
	if not check.get("allowed", false) or not check.has("distances"):
		return ""

	# A capsule can overlap the sphere before the actor's origin is in range.
	var nearest := ""
	var best := INF
	for id: String in check.distances:
		if not locked.is_empty() and id != locked:
			continue
		# A squad swing may only hit the ordered ID, even with a closer opponent.
		# It still needs the same live overlap, range, team and cooldown checks.
		if check.get("focused", false) and id != check.target_id:
			continue
		var entity: Dictionary = _state.entities.get(id, {})
		if entity.get("health", 0) <= 0 or entity.zone_id != actor.zone_id or entity.combat.team == actor.combat.team:
			continue
		var distance: float = check.distances[id]
		if distance <= rule.radius * rule.radius and (distance < best or (distance == best and id < nearest)):
			nearest = id
			best = distance
	if actor.has("brain") and check.get("target_id", "") != nearest:
		return ""
	return nearest


# Live commits only. No journal growth for ordinary damage, no callbacks during H19 replay.
func _confirm(operation: String, action: String, source: String, target: String, quantity: int) -> void:
	_serial += 1
	var receipt := {
		"serial": _serial, "operation_id": operation, "action": action,
		"source": source, "target": target, "quantity": quantity,
	}
	receipt.make_read_only()
	get_node("/root/SignalBus").emit_signal(&"module_operation_committed_3d", receipt)


func _strike(actor_id: String, nearest: String) -> void:
	var rule: Dictionary = _state.entities[actor_id].combat.melee
	_cooldown(actor_id, rule.cooldown_ms / 1000.0)
	_damage(actor_id, nearest, int(rule.damage))


func _damage(actor_id: String, target_id: String, power: int) -> void:
	# Melee and projectiles commit through the same H15 journal and H43 receipt.
	var bus := get_node("/root/SignalBus")
	var actor: Dictionary = _state.entities[actor_id]
	var target: Dictionary = _state.entities[target_id]
	var damage := mini(target.health, power)
	var health: int = target.health - damage
	target.health = health
	var operation := "defeat:" + target_id
	if health == 0:
		_defeat(target_id, actor_id)
		if target_id == _state.player_id:
			get_node("/root/StateMachine").game_over("defeat")
	_save()
	# Health only falls in H15. The resulting HP identifies the same hit across reloads.
	_confirm("hit:%s:%d" % [target_id, health], "damage", actor_id, target_id, damage)
	bus.emit_signal(&"module_damaged_3d", target_id, actor_id, damage, health)
	if health == 0:
		bus.emit_signal(&"module_defeated_3d", target_id, actor_id, operation)
		if _state.has("rewards") or target.get("retired", false):
			_publish_inventory(actor.zone_id)


func _cooldown(id: String, seconds: float) -> void:
	var timer := get_tree().create_timer(seconds, false, true)
	_recovering[id] = timer
	timer.timeout.connect(func(): _recovering.erase(id))


func _defeat(target: String, actor_id: String) -> void:
	var key := "defeat:" + target
	if _state.applied_operations.has(key):
		return
	_state.applied_operations[key] = {"action": "defeat", "actor_id": actor_id, "owner_id": target}
	var victim: Dictionary = _state.entities[target]
	if victim.get("brain") == "worker":
		# Permanent loss. Keep the ID and any unfinished ticket, never spawn
		# a substitute or refund ingredients. Save replay derives the same rule.
		victim.retired = true
	var actor: Dictionary = _state.entities[actor_id]
	if actor_id == _state.player_id or actor.get("squad_member", false):
		_resolve_rewards("defeated:" + target, key)


func _resolve_rewards(event: String, operation: String) -> void:
	# Consume committed facts here, before publishing them. Bus notifications are never commands.
	var rules: Dictionary = _state.get("rewards", {})
	if not rules.has(event):
		return
	var player: Dictionary = _state.entities[_state.player_id]
	var journal: Dictionary = _state.applied_operations
	var pending := [{"event": event, "cause": operation}]
	while not pending.is_empty():
		var fact: Dictionary = pending.pop_front()
		for rule: Dictionary in rules.get(fact.event, []):
			var key := "reward:" + String(rule.rule_id)
			if journal.has(key):
				continue
			match rule.command:
				"equip":
					player.combat.melee.damage = int(player.combat.melee.damage) + int(rule.damage_bonus)
				"grant":
					# Dedicated loot items have no initial balance or other producer.
					var items: Dictionary = player.inventory.duplicate()
					if not _adjust(items, {rule.resource_id: int(rule.quantity)}, 1):
						continue
					player.inventory = items
					pending.append({"event": "granted:" + String(rule.resource_id), "cause": key})
				"unlock":
					# The journal entry itself is the exchange prerequisite.
					pass
				_:
					continue
			journal[key] = {"action": rule.command, "cause": fact.cause, "actor_id": _state.player_id}


func _restore_position(zone_id: String, entity_id: String, result: Dictionary) -> void:
	var zone: Dictionary = _state.zone_snapshot
	var positions: Dictionary = zone.positions if zone.zone_id == zone_id else _state.inactive_zones.get(zone_id, {})
	if positions.has(entity_id):
		var xyz: Array = positions[entity_id]
		result.position = Vector3(xyz[0], xyz[1], xyz[2])


func _commit_zone(source: String, target: String, leaving: Dictionary, entering: Dictionary, result: Dictionary) -> void:
	# Accept complete local snapshots only. No nodes, stale player copies or callbacks during commit.
	var actor: String = _state.player_id
	if source != _state.zone_snapshot.zone_id or source == target or not entering.has(actor):
		return
	var saved := {source: {}, target: {}}
	for id: String in _state.entities:
		var zone_id: String = target if id == actor else _state.entities[id].zone_id
		if not saved.has(zone_id):
			continue
		var pos = (leaving if zone_id == source else entering).get(id)
		if not pos is Vector3 or not pos.is_finite():
			return
		saved[zone_id][id] = [pos.x, pos.y, pos.z]
	if leaving.size() != saved[source].size() or entering.size() != saved[target].size():
		return
	if entering.size() < 2:  # Every zone change needs at least the actor and a destination entry.
		return
	_state.inactive_zones[source] = saved[source]
	_state.inactive_zones.erase(target)
	_state.zone_snapshot = {"zone_id": target, "positions": saved[target]}
	_state.entities[actor].zone_id = target
	result.ok = true


func _record_position(zone_id: String, entity_id: String, position: Vector3) -> void:
	var zone: Dictionary = _state.zone_snapshot
	if zone.zone_id != zone_id or not zone.positions.has(entity_id) or not position.is_finite():
		return
	var xyz := [position.x, position.y, position.z]
	if zone.positions[entity_id] != xyz:
		zone.positions[entity_id] = xyz
		get_node("/root/SignalBus").emit_signal(&"module_position_recorded_3d", zone_id, entity_id)


func _operation_id(owner_id: String, owner: Dictionary) -> String:
	# H06 IDs are scoped to one owner. WorldId cannot contain the separator.
	var rule: Dictionary = owner.interactable
	var ordinal: int = 1 if rule.one_shot else owner.get("grants", 0) + 1
	return "%s:%s:%s:%d" % [rule.action, owner_id, rule.token_id, ordinal]


func _exchange_id(owner_id: String, owner: Dictionary) -> String:
	return "exchange:%s:%d" % [owner_id, owner.get("exchanges", 0) + 1]


func _request_interaction(owner_id: String, actor_id: String) -> bool:
	var owner: Dictionary = _state.entities.get(owner_id, {})
	if owner.has("exchange"):
		return apply_exchange(_exchange_id(owner_id, owner), owner_id, actor_id, 1)
	elif owner.has("interactable"):
		return apply_grant(_operation_id(owner_id, owner), owner_id, actor_id, owner.interactable.token_id)
	elif _state.has("order"):
		var order: Dictionary = _state.order
		if owner_id in [order.station_id, order.customer_id]:
			return apply_order(order.order_id, owner_id, actor_id, order.product_id)
	return false


func _interaction_position(owner_id: String, actor_id: String) -> Vector3:
	# Only the current registry can confirm reach. The command cannot supply its own position.
	if _state.entities[owner_id].get("health", 1) == 0 or _state.entities[actor_id].get("health", 1) == 0:
		return Vector3.INF
	var result := {}
	get_node("/root/SignalBus").emit_signal(&"module_check_interaction_3d", owner_id, actor_id, result)
	return result.get("position", Vector3.INF) if result.get("allowed", false) else Vector3.INF


func _adjust(staged: Dictionary, bundle: Dictionary, batches: int) -> bool:
	# Only adjust private copies. Each factor fits 31 bits, the product fits int64.
	for id: String in bundle:
		var balance: int = staged.get(id, 0) + bundle[id] * batches
		if balance < 0 or balance > MAX_QUANTITY:
			return false
		staged[id] = balance
	return true


func _defense_pending() -> bool:
	var target: String = _state.get("build", {}).get("requires_defeat", "")
	return not target.is_empty() and not _state.applied_operations.has("defeat:" + target)


func _read_build(result: Dictionary) -> void:
	result.locked = _defense_pending()
	result.zone = _state.build.zone_id
	result.price = _state.build.price.duplicate()
	result.plot = _plot()
	result.placements = _state.placements.values().duplicate(true)


func _build(point: Vector3, turn: int, commit: bool, result: Dictionary) -> void:
	_edit_build("build", "", point, turn, commit, result)


func _edit_build(action: String, id: String, point: Vector3, turn: int, commit: bool, result: Dictionary) -> void:
	result.clear()
	if _building or _state.zone_snapshot.zone_id != _state.build.zone_id:
		result.reason = "inactive"
		return
	_building = true
	result.merge(_change_build(action, id, point, turn, commit, true))
	_building = false


func _footprint(point: Vector3, turn: int) -> Rect2:
	var size := Vector2(2, 1) if turn % 2 == 0 else Vector2(1, 2)
	var corner := Vector2(point.x, point.z) - size * 0.5
	return Rect2((corner + Vector2(0.5, 0.5)).floor(), size)


func _plot() -> Rect2:
	# Only whole floor cells with clearance from each wall.
	var half: Array = _state.build.half_extent
	var limit := Vector2(half[0], half[1]).ceil() - Vector2.ONE
	return Rect2(-limit, 2 * limit)


func _change_build(action: String, id: String, point: Vector3, turn: int, commit: bool, live: bool) -> Dictionary:
	# Apply the same gate to a live click and H19 replay, in journal order.
	if _defense_pending():
		return {"reason": "inactive"}
	var rule: Dictionary = _state.build
	var current: Dictionary = _state.placements
	var journal: Dictionary = _state.applied_operations
	if action == "build":
		if not id.is_empty():
			return {"reason": "invalid"}
	elif action not in ["move_build", "remove_build"] or not current.has(id):
		return {"reason": "missing"}
	if action == "remove_build":
		# The live instance, not the caller, owns the refund and the location.
		var old: Dictionary = current[id]
		point = Vector3(old.x, 0, old.z)
		turn = old.turn
	if not point.is_finite() or turn < 0 or turn > 3:
		return {"reason": "invalid"}
	var rect := _footprint(point, turn)
	var pos := rect.get_center()
	var center := Vector3(pos.x, 0, pos.y)
	var result := {"center": center}
	var half := Vector2(rule.half_extent[0], rule.half_extent[1])
	if absf(pos.x) > half.x or absf(pos.y) > half.y:
		result.reason = "outside"
	elif not _plot().encloses(rect):
		result.reason = "wall"
	else:
		for placed: Dictionary in current.values():
			if placed.instance_id != id and rect.intersects(_footprint(Vector3(placed.x, 0, placed.z), placed.turn)):
				result.reason = "occupied"
				break
	if result.has("reason"):
		return result

	var site := {"id": id, "action": action, "commit": commit}
	if live:
		get_node("/root/SignalBus").emit_signal(&"module_check_build_3d", rule.zone_id, center, turn, site)
		result.reason = site.get("reason", "inactive") if site.get("allowed", false) else "inactive"
		if result.reason != "ok":
			return result
	var player: Dictionary = _state.entities[_state.player_id]
	var budget: Dictionary = player.inventory.duplicate()
	# Moving is free. Demolition refunds 100% once, or fails atomically on overflow.
	if action != "move_build" and not _adjust(budget, rule.price, -1 if action == "build" else 1):
		result.reason = "funds" if action == "build" else "overflow"
		return result
	result.reason = "ok"
	if not commit:
		return result

	# Keep H24 IDs for first use. Reusing the same cells must never resurrect
	# a demolished ID or overwrite a purchase needed by ordered H19 replay.
	var key := "%s:%s:%d" % [action, id, journal.size()]
	if action == "build":
		id = "build:%s:%s:%d:%d" % [rule.object_id, rule.zone_id, rect.position.x, rect.position.y]
		if journal.has(id):
			id += ":%d" % journal.size()
		key = id
	var record := {
		"action": action, "actor_id": _state.player_id, "instance_id": id, "object_id": rule.object_id,
		"zone_id": rule.zone_id, "x": pos.x, "z": pos.y, "turn": turn,
	}
	if live:
		# The installer only swaps a validated mesh and collider. Until it
		# succeeds, the original budget, occupancy and journal remain intact.
		var installed := {}
		get_node("/root/SignalBus").emit_signal(&"module_install_build_3d", record.duplicate(), site.mesh, installed)
		if not installed.get("ok", false):
			result.reason = "inactive"
			return result
	player.inventory = budget
	if action == "remove_build":
		current.erase(id)
	else:
		current[id] = record
	journal[key] = record
	result.instance_id = id
	result.operation_id = key
	if live:
		_save()
		if action == "build":
			_confirm(key, action, rule.object_id, id, 1)
		get_node("/root/SignalBus").emit_signal(&"module_built_3d", record.duplicate())
		_publish_inventory(rule.zone_id)
	return result


func apply_exchange(operation_id: String, owner_id: String, actor_id: String, quantity: Variant) -> bool:
	# The caller cannot supply a discount, a reward or an alternate account.
	if not quantity is int or quantity < 1 or quantity > MAX_QUANTITY:
		return false
	var owner: Dictionary = _state.entities.get(owner_id, {})
	if not owner.has("exchange") or actor_id != _state.player_id or _state.applied_operations.has(operation_id):
		return false
	var position := _interaction_position(owner_id, actor_id)
	if not position.is_finite() or owner.zone_id != _state.zone_snapshot.zone_id \
			or operation_id != _exchange_id(owner_id, owner):
		return false

	if not _exchange(operation_id, owner_id, owner, quantity, true):
		return false
	_state.zone_snapshot.positions[actor_id] = [position.x, position.y, position.z]
	_save()
	_confirm(operation_id, "exchange", owner_id, actor_id, quantity)
	get_node("/root/SignalBus").emit_signal(&"module_exchanged_3d", owner_id, actor_id, operation_id)
	_publish_inventory(owner.zone_id)
	return true


func _exchange(operation_id: String, owner_id: String, owner: Dictionary, quantity: int, feedback: bool) -> bool:
	var actor_id: String = _state.player_id
	var rule: Dictionary = owner.exchange
	if rule.has("requires") and (quantity != 1 or owner.has("exchanges")):
		return false
	var source: Dictionary = _state.entities[rule.source_id]
	var recipient: Dictionary = _state.entities[rule.recipient_id]
	# Stage the whole debit before any credit, even for the same account and resource.
	var paid: Dictionary = source.get("inventory", {}).duplicate()
	if not _adjust(paid, rule.price, -quantity):
		if feedback and rule.has("requires"):
			_publish_rewards("Insufficient funds")
		return false
	if rule.has("requires") and not _state.applied_operations.has(rule.requires):
		if feedback:
			_publish_rewards("Locked")
		return false
	var received: Dictionary = paid if rule.source_id == rule.recipient_id else recipient.get("inventory", {}).duplicate()
	if not _adjust(received, rule.grant, quantity):
		return false
	# Keep one slot for the batch already paid for, then reserve its item until delivery.
	if _state.has("order"):
		var order: Dictionary = _state.order
		if order.status == "cooking" and rule.recipient_id == actor_id and received.get(order.product_id, 0) == MAX_QUANTITY:
			return false
		if order.status == "ready" and rule.source_id == actor_id and paid.get(order.product_id, 0) == 0:
			return false

	# No await or callback between the first write and the journal entry.
	source.inventory = paid
	recipient.inventory = received
	owner.exchanges = owner.get("exchanges", 0) + 1
	_state.applied_operations[operation_id] = {
		"action": "exchange", "owner_id": owner_id, "actor_id": actor_id, "quantity": quantity,
		"source_id": rule.source_id, "recipient_id": rule.recipient_id,
	}
	_resolve_rewards("exchanged:" + owner_id, operation_id)
	return true


func apply_order(order_id: String, owner_id: String, actor_id: String, product_id: String) -> bool:
	# E at the station starts one batch. Only E at the customer can settle it.
	var order: Dictionary = _state.get("order", {})
	if order.is_empty() or order.order_id != order_id or actor_id != _state.player_id:
		return false
	if owner_id not in [order.station_id, order.customer_id]:
		return false
	var position := _interaction_position(owner_id, actor_id)
	if not position.is_finite() or _state.entities[owner_id].zone_id != _state.zone_snapshot.zone_id:
		return false
	if product_id != order.product_id:
		_publish_order("Wrong item")
		return false
	var staged: Dictionary = _state.entities[actor_id].inventory.duplicate()
	var next: String
	if owner_id == order.station_id and (order.status == "requested" or (order.status == "served" and order.has("follow_up"))):
		if order.has("after_visit") and not _state.inactive_zones.has(order.after_visit):
			_publish_order("Return from " + order.after_visit + " first")
			return false
		next = "cooking"
	elif owner_id == order.customer_id and order.status == "ready":
		next = "served"
	else:
		return false
	var error := _stage_order(next, staged)
	if not error.is_empty():
		_publish_order(error)
		return false
	_state.zone_snapshot.positions[actor_id] = [position.x, position.y, position.z]
	_commit_order(next, owner_id, staged)
	return true


func _cook_lost() -> bool:
	var id: String = _state.order.get("worker_id", "")
	return _state.entities.get(id, {}).get("retired", false)


func _stage_order(status: String, staged: Dictionary) -> String:
	var order: Dictionary = _state.order
	if status != "served" and _cook_lost():
		return "Cook unavailable"
	match status:
		"cooking":
			if not _adjust(staged, order.ingredients, -1):
				return "Missing ingredients"
			if staged.get(order.product_id, 0) == MAX_QUANTITY:
				return "Inventory full"
		"ready":
			if not _adjust(staged, {order.product_id: 1}, 1):
				return "Inventory full"
		"served":
			if not _adjust(staged, {order.product_id: 1}, -1) or not _adjust(staged, order.payment, 1):
				return "Cannot settle order"
	return ""


func _station_active() -> bool:
	var order: Dictionary = _state.order
	if _state.entities[order.station_id].zone_id != _state.zone_snapshot.zone_id:
		return false
	if not order.has("worker_id"):
		return true
	if _cook_lost():
		return false
	var result := {}
	get_node("/root/SignalBus").emit_signal(&"module_check_work_3d", order.worker_id, result)
	return result.get("working", false)


func _physics_process(delta: float) -> void:
	# Scaled Godot physics time only. No wall clock or catch-up after returning to the station zone.
	if not get_node("/root/StateMachine").is_game_active():
		return
	var paused := not _station_active()
	if paused != _order_paused:
		_publish_order()
	if paused:
		return
	var order: Dictionary = _state.order
	var previous: float = order.remaining_ms
	order.remaining_ms = maxf(0.0, previous - delta * 1000.0)
	if is_zero_approx(order.remaining_ms):
		order.remaining_ms = 0.0
		var staged: Dictionary = _state.entities[_state.player_id].inventory.duplicate()
		if _stage_order("ready", staged).is_empty():
			_commit_order("ready", order.station_id, staged)
	elif ceili(previous / 1000.0) != ceili(order.remaining_ms / 1000.0):
		_publish_order()


func _record_order(status: String, owner_id: String, staged: Dictionary) -> String:
	# Each forward-only transition owns one journal entry. Publish only after all writes.
	var order: Dictionary = _state.order
	var actor: String = _state.player_id
	# Keep the served ticket intact during refusals. Only the successful debit
	# advances the queue. The identical transition is used during journal replay.
	if status == "cooking" and order.status == "served":
		order.order_id = order.follow_up.order_id
		order.payment = order.follow_up.payment
		order.remaining_ms = order.duration_ms
		order.erase("follow_up")
	var operation := "order:%s:%s" % [order.order_id, status]
	_state.entities[actor].inventory = staged
	order.status = status
	_state.applied_operations[operation] = {
		"action": status, "owner_id": owner_id, "actor_id": actor, "order_id": order.order_id,
	}
	return operation


func _commit_order(status: String, owner_id: String, staged: Dictionary) -> void:
	var operation := _record_order(status, owner_id, staged)
	var actor: String = _state.player_id
	set_physics_process(status == "cooking")
	_save()
	if status == "served":
		_confirm(operation, status, owner_id, actor, 1)
	if status != "ready":
		get_node("/root/SignalBus").emit_signal(&"module_order_action_3d", owner_id, actor, operation)
	_publish_inventory(_state.zone_snapshot.zone_id)


func _publish_order(feedback := "") -> void:
	var order: Dictionary = _state.order
	_order_paused = order.status == "cooking" and not _station_active()
	var ticket := order.duplicate(true)
	if _state.get("build", {}).has("requires_defeat") and order.status == "served":
		ticket.resume_station = not _defense_pending()
	if _cook_lost():
		ticket.worker_lost = true
	get_node("/root/SignalBus").emit_signal(&"module_order_3d", ticket, _order_paused, feedback)


func apply_grant(operation_id: String, owner_id: String, actor_id: String, token_id: String) -> bool:
	var zone: Dictionary = _state.zone_snapshot
	var owner: Dictionary = _state.entities.get(owner_id, {})
	var rule: Dictionary = owner.get("interactable", {})
	if actor_id != _state.player_id or _state.applied_operations.has(operation_id):
		return false
	if rule.is_empty() or owner.zone_id != zone.zone_id or rule.action != "grant_token" or rule.token_id != token_id:
		return false
	var position := _interaction_position(owner_id, actor_id)
	if not position.is_finite():
		return false
	if _state.flags.has(owner_id) or operation_id != _operation_id(owner_id, owner):
		return false

	# All checks precede these synchronous writes. No callbacks until the full commit.
	_grant(operation_id, owner_id, owner)
	zone.positions[actor_id] = [position.x, position.y, position.z]
	_save()
	get_node("/root/SignalBus").emit_signal(&"module_token_granted", owner_id, actor_id, rule.action, token_id, operation_id)
	_publish_inventory(zone.zone_id)
	return true


func _grant(operation_id: String, owner_id: String, owner: Dictionary) -> void:
	var actor_id: String = _state.player_id
	var rule: Dictionary = owner.interactable
	var token_id: String = rule.token_id
	var inventory: Dictionary = _state.entities[actor_id].inventory
	inventory[token_id] = inventory.get(token_id, 0) + 1
	if rule.one_shot:
		_state.flags[owner_id] = true
	else:
		owner.grants = owner.get("grants", 0) + 1
	_state.applied_operations[operation_id] = {
		"owner_id": owner_id, "actor_id": actor_id, "action": rule.action, "token_id": token_id,
	}


func _publish_inventory(zone_id: String) -> void:
	if zone_id != _state.zone_snapshot.zone_id:
		return
	var bus := get_node("/root/SignalBus")
	var inventory: Dictionary = _state.entities[_state.player_id].inventory
	var resources: Dictionary = _state.get("resources", {})
	var total := 0
	for id: String in inventory:
		if not resources.has(id):
			total += inventory[id]
	bus.emit_signal(&"module_token_count_3d", total)
	if not resources.is_empty():
		bus.emit_signal(&"module_inventory_3d", resources.duplicate(), inventory.duplicate())
	if not _offers.is_empty():
		_publish_rewards()
	if _state.has("order"):
		_publish_order()


func _publish_rewards(feedback := "") -> void:
	var offers := {}
	for id: String in _offers:
		var rule: Dictionary = _offers[id]
		offers[id] = {
			"price": rule.price.duplicate(), "grant": rule.grant.duplicate(),
			"loot_id": rule.get("loot_id", ""),
			"available": _state.applied_operations.has(rule.requires),
			"used": _state.entities[id].has("exchanges"),
		}
		if rule.has("recipe_id"):
			offers[id].recipe = rule.recipe_id
			offers[id].home = _state.entities[id].zone_id
			offers[id].local = offers[id].home == _state.zone_snapshot.zone_id
	var damage := int(_state.entities[_state.player_id].combat.melee.damage)
	get_node("/root/SignalBus").emit_signal(&"module_rewards_3d", damage, offers, feedback)
