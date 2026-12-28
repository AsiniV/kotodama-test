extends "res://scripts/modules/navigation_3d.gd"
## A managed actor has one H16 navigator. Decide before the H14 clock and H05 body.
## Priority: a worker's point order, then combat, then the outstanding cooking job.
enum State { IDLE, WORK, MOVE, ATTACK }
const ALLOWED := {
	State.IDLE: [State.WORK, State.MOVE, State.ATTACK],
	State.WORK: [State.IDLE, State.MOVE],
	State.MOVE: [State.IDLE, State.WORK, State.ATTACK],
	State.ATTACK: [State.IDLE, State.MOVE],
}

var state := State.IDLE
var source := ""
var target_id := ""
var _station := ""
var _post: Vector3
var _retry := 0.0
var _sync_work := false
@onready var _id: String = _body.get_meta("entity_id")


func _ready() -> void:
	super._ready()
	process_physics_priority = -1
	_move_source = &"brain"
	_bus.connect(&"module_order_3d", _order)
	_bus.connect(&"module_group_control_3d", _group_control)
	_bus.connect(&"module_check_work_3d", _check_work)
	_bus.connect(&"module_check_melee_3d", _check_melee)
	_bus.connect(&"module_defeated_3d", _defeated)
	_bus.connect(&"module_snapshot_3d", _snapshot)
	var session := {}
	_bus.emit_signal(&"module_session_3d", session)
	_sync_work = session.resuming and _body.get_meta("brain") == "worker"
	if session.goals.has(_id):
		var point: Array = session.goals[_id]
		_change(State.MOVE, "player")
		super._request(_body, Vector3(point[0], point[1], point[2]))


func _snapshot(_positions: Dictionary, goals: Dictionary) -> void:
	if source == "player" and _active and _region != null:
		goals[_id] = [_goal.x, _goal.y, _goal.z]


func _order(ticket: Dictionary, _paused: bool, _feedback: String) -> void:
	if ticket.get("worker_id", "") == _id:
		# Staff the counter after defense without reopening or paying the served order.
		var working: bool = ticket.status == "cooking" or ticket.get("resume_station", false)
		_station = ticket.station_id if working else ""
		if _station.is_empty() and source == "work":
			_change(State.IDLE)


func _check_work(worker: String, result: Dictionary) -> void:
	if worker == _id and state == State.WORK and _body.can_process():
		result.working = true


func _check_melee(actor: String, result: Dictionary) -> void:
	if actor == _id and state == State.ATTACK:
		result.target_id = target_id
		result.focused = source == "squad"


func _defeated(victim: String, _attacker: String, _operation: String) -> void:
	if victim == _id or (victim == target_id and source != "squad"):
		var stats := {}
		_bus.emit_signal(&"module_read_combat_3d", victim, stats)
		if stats.get("health", -1) == 0:
			_change(State.IDLE)


func _context() -> Dictionary:
	var result := {}
	if source == "squad":
		result.focus = target_id
	if _region != null and is_inside_tree():
		_bus.emit_signal(&"module_brain_context_3d", _body, _station, result)
	return result if result.get("installed", false) and result.get("enabled", false) else {}


func _change(next: State, intent := "", target := "") -> void:
	if state == next and source == intent and target_id == target:
		return
	if state != next and next not in ALLOWED[state]:
		push_error("Illegal actor transition %s -> %s" % [State.keys()[state], State.keys()[next]])
		return
	if state == State.ATTACK:
		_bus.emit_signal(&"module_cancel_melee_3d", _body.get_instance_id())
	_active = false
	_pending = false
	state = next
	source = intent
	target_id = target


# A queued member yields to the group even while waiting to enter a doorway.
# Release invalidates H16's pending path before the next order can reuse this ID.
func _group_control(body: CharacterBody3D, held: bool, result: Dictionary) -> void:
	if body != _body or _body.get_meta("brain") != "worker":
		return
	if held:
		var facts := _context()
		if not facts.get("group", false):
			return
		if result.has("target_id"):
			if not facts.squad or not _body.has_node("Melee"):
				return
			if source != "return":
				_post = _body.global_position
			_retry = 0.0
			_change(State.MOVE, "squad", result.target_id)
		else:
			_change(State.MOVE, "group")
		result.accepted = true
	elif source == "squad":
		# H14 keeps the cook bound to the outstanding ticket. Other workers
		# return to their own posts, with no new bodies or assignments.
		_change(State.IDLE)
		if _station.is_empty() and _body.can_process() and not _body.is_queued_for_deletion():
			_change(State.MOVE, "return")
			super._request(_body, _post)
	elif source == "group":
		_change(State.IDLE)


func _request(body: CharacterBody3D, point: Vector3) -> void:
	# H16 point orders may replace a worker order, never commandeer a hostile actor.
	if body != _body or _body.get_meta("brain") != "worker" or not point.is_finite():
		return
	var facts := _context()
	if facts.get("command", false):
		_change(State.MOVE, "player")
	elif source != "group" or not facts.get("group", false):
		return
	super._request(body, point)


func _finish(reason: String) -> void:
	if source == "squad":
		# H22 owns release, including a failed pursuit.
		super._finish(reason)
		return
	if reason in ["stuck", "unreachable", "map_unavailable"] and source not in ["player", "group"]:
		_retry = 0.5
	_change(State.IDLE)
	super._finish(reason)


func _exit_tree() -> void:
	super._exit_tree()
	_change(State.IDLE)
	_station = ""
	_goal = Vector3.ZERO
	_retry = 0.0


func _physics_process(delta: float) -> void:
	# Restored Area3D overlaps become available after the first unpaused step.
	# Until then an assigned cook must not start a spurious trip to the counter.
	if _sync_work:
		_sync_work = false
		return
	var facts := _context()
	if facts.is_empty():
		# H09 locks the source while staging a door. Freeze a point order until
		# rollback resumes it or H16 reports zone_changed on actual tree exit.
		if source not in ["player", "group", "squad", "return"]:
			_change(State.IDLE)
		return
	_retry = maxf(0.0, _retry - delta)
	if (source == "player" and facts.command) or (source == "group" and facts.group) or source == "return":
		super._physics_process(delta)
		return
	if source == "squad" and (not facts.squad or not facts.has("enemy")):
		# The group releases all survivors together, including on target loss.
		return
	if _retry > 0.0:
		_change(State.IDLE)
		return

	if (facts.combat or source == "squad") and facts.has("enemy"):
		var intent := "squad" if source == "squad" else "combat"
		if state == State.WORK:
			_change(State.IDLE)
			return
		if facts.in_range:
			_change(State.ATTACK, intent, facts.enemy)
			_bus.emit_signal(&"module_request_melee_3d", _id)
			return
		_change(State.MOVE, intent, facts.enemy)
		# Reuse a path while the opponent stays near its last known position.
		if not _active or _goal.distance_to(facts.point) > 0.20:
			super._request(_body, facts.point)
	elif facts.has("station"):
		if state == State.ATTACK:
			_change(State.IDLE)
			return
		if facts.in_reach:
			_change(State.WORK, "work", _station)
			return
		_change(State.MOVE, "work", _station)
		if not _active:
			# Aim outside the solid counter but within H14's 1.5 m interaction sphere.
			var offset: Vector3 = (_body.global_position - facts.station).slide(Vector3.UP)
			super._request(_body, facts.station + offset.normalized() * 1.2)
	else:
		_change(State.IDLE)
		return
	super._physics_process(delta)
