extends Node
## One H34 player per H05 body. Run after the slide, even when H16 or H17 supplied the intent.
@export var confirmed_only := false
@onready var _body := get_parent() as CharacterBody3D
@onready var _id: String = _body.get_meta("entity_id")
@onready var _view := _body.get_instance_id()
@onready var _bus := get_node("/root/SignalBus")
@onready var _visual := _body.get_node("Visual") as Node3D
@onready var _player := _body.get_node_or_null("Visual/Model/AnimationPlayer") as AnimationPlayer

enum Swing { NONE, WINDUP, CONTACT, RECOVERY }
var _swing := Swing.NONE
var _station := ""
var _target := ""
var _impact: float


func _ready() -> void:
	if _player == null:
		set_physics_process(false) # H34 already reported the rejected rig.
		return
	process_physics_priority = 2
	_player.callback_mode_process = AnimationMixer.ANIMATION_CALLBACK_MODE_PROCESS_MANUAL
	# All six H34 tracks have the same five validated key times. Key 2 is the strike.
	_impact = _player.get_animation(&"attack").track_get_key_time(0, 2)
	_bus.connect(&"module_order_3d", _order)
	if confirmed_only:
		# H15 has immediate damage. Animate its receipt without reserving or issuing a second strike.
		_bus.connect(&"module_damaged_3d", _hit)
	else:
		_bus.connect(&"module_melee_started_3d", _start)
		_bus.connect(&"module_check_melee_3d", _check_contact)
		_bus.connect(&"module_cancel_melee_3d", _cancel)
	_bus.connect(&"module_mode_changed_3d", _mode_changed)
	_bus.connect(&"module_defeated_3d", _defeated)


func _order(ticket: Dictionary, paused: bool, _feedback: String) -> void:
	_station = ""
	if paused or ticket.status != "cooking":
		return
	var cook: String = ticket.get("worker_id", "")
	if cook == _id or (cook.is_empty() and _body.is_in_group("player")):
		_station = ticket.station_id


func _working() -> bool:
	if _station.is_empty():
		return false
	if _body.has_meta("brain"):
		return true # H14 only unpauses the assigned H17 worker at the counter.
	# An unattended H14 batch can continue after the player walks away.
	var check := {}
	_bus.emit_signal(&"module_check_interaction_3d", _station, _id, check)
	return check.get("allowed", false) and check.has("position")


func _face(target: String) -> void:
	var result := {}
	_bus.emit_signal(&"module_target_position_3d", target, result)
	if result.has("point"):
		var direction: Vector3 = (result.point - _visual.global_position).slide(Vector3.UP)
		if not direction.is_zero_approx():
			_visual.look_at(_visual.global_position + direction)


func _hit(target: String, actor: String, _damage: int, _health: int) -> void:
	if actor == _id:
		_start(_view, target)


func _start(view: int, target: String) -> void:
	if view != _view or _swing != Swing.NONE:
		return
	_target = target
	_swing = Swing.RECOVERY if confirmed_only else Swing.WINDUP
	_face(_target)
	_player.play(&"attack")
	_player.advance(0.0)


func _check_contact(actor: String, result: Dictionary) -> void:
	if actor == _id and _swing == Swing.CONTACT:
		result.contact = _view


func _cancel(view: int) -> void:
	if view == _view and _swing == Swing.WINDUP:
		_finish()


func _mode_changed(_previous: String, _current: String) -> void:
	_finish()


func _defeated(victim: String, _actor: String, _operation: String) -> void:
	if victim == _id or (victim == _target and _swing == Swing.WINDUP):
		_finish()


func _exit_tree() -> void:
	_finish()


func _finish() -> void:
	if _swing == Swing.NONE:
		return
	_target = ""
	_swing = Swing.NONE
	_player.play(&"idle")
	_player.advance(0.0)
	if not confirmed_only:
		_bus.emit_signal(&"module_melee_finished_3d", _id, _view)


func _advance_attack(delta: float) -> void:
	if _player.current_animation != &"attack" or not _player.is_playing():
		_finish()
		return
	# Split a crossing tick so damage observers see the exact key, even at low tick rates.
	var until_hit := _impact - _player.current_animation_position
	if _swing == Swing.WINDUP and (until_hit <= delta or is_equal_approx(until_hit, delta)):
		_face(_target)
		_player.advance(until_hit)
		delta = maxf(0.0, delta - until_hit)
		_swing = Swing.CONTACT
		var result := {}
		_bus.emit_signal(&"module_melee_contact_3d", _id, _view, result)
		if not result.get("hit", false) or _swing != Swing.CONTACT:
			_finish()
			return
		_swing = Swing.RECOVERY
	_player.advance(delta)
	if not _player.is_playing():
		_finish()


func _physics_process(delta: float) -> void:
	# A confirmed swing owns the pose through recovery. No root tracks or velocity writes.
	if _swing != Swing.NONE:
		_advance_attack(delta)
		if _swing != Swing.NONE:
			return
		delta = 0.0

	# Horizontal motion wins over work, then idle. A held key against a wall is stationary.
	var velocity := _body.get_real_velocity().slide(Vector3.UP)
	var moving := _body.is_physics_processing() and velocity.length_squared() > 0.0001
	var next := &"walk" if moving else (&"work" if _working() else &"idle")
	if moving:
		_visual.look_at(_visual.global_position + velocity)
		delta *= minf(1.0, velocity.length() / _body.WALK_SPEED)
	elif next == &"work" and _player.current_animation != next:
		_face(_station)
	if _player.current_animation != next:
		_player.play(next)
	_player.advance(delta)
