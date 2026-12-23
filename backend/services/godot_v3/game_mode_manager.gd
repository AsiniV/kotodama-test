extends Node
## One router for the lifetime of a room. InputManager owns the fixed InputMap.
signal module_request_mode_3d(mode_id: String, trigger_id: String, action: String, result: Dictionary)
signal module_mode_changed_3d(previous: String, current: String)
signal module_mode_action_3d(mode_id: String, action: String, position: Vector2)
signal module_move_input_3d(stick: Vector2)

const DIRECTIONS := ["move_left", "move_right", "move_up", "move_down"]

var _bus: Node
var _plan: Dictionary
var _active := {}
var _switching := false
var _blocked := {}
var _mouse_down := false
var _overview: Transform3D
var _size: float
var _distance: float

@onready var _state := get_node("/root/StateMachine")
@onready var _room := get_parent()
@onready var _camera := get_viewport().get_camera_3d()
@onready var _view := _camera.get_parent() as Node3D
@onready var _label := _room.get_node_or_null("HUD/Mode") as Label
@onready var _tokens := _room.get_node_or_null("HUD/Tokens") as Label


func _enter_tree() -> void:
	# Player adapters subscribe in _ready, including after H07 body replacement.
	_bus = get_node("/root/SignalBus")
	for channel in get_signal_list():
		if String(channel.name).begins_with("module_") and not _bus.has_signal(channel.name):
			_bus.add_user_signal(channel.name, channel.args)


func _ready() -> void:
	_plan = JSON.parse_string(FileAccess.get_file_as_string("res://data/modes_3d.json"))
	_overview = _view.transform
	_size = _camera.size
	_distance = _camera.position.z
	_state.state_changed.connect(_state_changed)
	_bus.connect(&"module_request_mode_3d", _request)
	_bus.connect(&"module_check_interaction_3d", _check_interaction)
	if not _switch(_plan.start):
		push_error("Cannot prepare the initial 3D mode")


func _player() -> CharacterBody3D:
	return _room.get_node_or_null(_room.get("player_path")) as CharacterBody3D


func _enabled() -> bool:
	return not _switching and not _active.is_empty() and not get_tree().paused and _state.is_game_active()


func _direct(action: String) -> bool:
	return _active.controls == "character" and action in _active.allowed_actions


func _check_interaction(_owner: String, _actor: String, result: Dictionary) -> void:
	result.allowed = _enabled() and _direct("interact")


func _state_changed(_old: int, _new: int) -> void:
	_clear_input()


func _clear_input() -> void:
	# Do not release or rebind shared Core actions. Wait for neutral in this context.
	_blocked.clear()
	for key in DIRECTIONS:
		if Input.is_action_pressed(key):
			_blocked[key] = true
	# Cancel even a player order already queued for the current physics tick.
	var body := _player()
	if body != null:
		_bus.emit_signal(&"module_desired_move_3d", body, &"player", Vector3.ZERO)


func _request(target: String, trigger: String, action: String, result: Dictionary) -> void:
	result.ok = false
	if not _enabled():
		result.reason = "inactive"
		return
	if not _plan.modes.has(target):
		result.reason = "unknown_mode"
		return
	var routes: Dictionary = _plan.routes.get(_active.mode_id, {})
	var edge: Dictionary = routes.get(trigger, {})
	if edge.is_empty() or edge.target != target or edge.action != action or not _condition_met(edge.condition):
		result.reason = "unavailable"
		return
	result.ok = _switch(target)
	result.reason = "ok" if result.ok else "prepare_failed"


func _condition_met(condition: Variant) -> bool:
	if condition is bool:
		return condition
	var result := {}
	_bus.emit_signal(&"module_check_flag_3d", condition.flag, result)
	return result.get("value", false)


func _switch(target: String) -> bool:
	_switching = true
	_clear_input()
	var next: Dictionary = _plan.modes[target]
	# Stage both views before touching the current camera, UI or routing table.
	# Failure only needs to reopen the previous input context.
	var prepared := _prepare(next)
	if prepared.is_empty():
		_switching = false
		return false
	var previous: String = _active.get("mode_id", "")
	_view.transform = prepared.view
	_camera.position.z = prepared.distance
	_camera.size = prepared.size
	_camera.projection = prepared.projection
	if _tokens != null:
		_tokens.visible = next.ui == "hud"
	if _label != null:
		_label.text = prepared.caption
	_active = next
	_bus.emit_signal(&"module_mode_changed_3d", previous, target)
	_switching = false
	return true


func _prepare(mode: Dictionary) -> Dictionary:
	if mode.controls not in ["character", "pointer"] or _player() == null:
		return {}
	if not is_instance_valid(_camera) or not _camera.is_current():
		return {}
	var view := _overview
	var size := _size
	var distance := _distance
	var projection := Camera3D.PROJECTION_ORTHOGONAL
	match mode.camera:
		"overhead":
			pass
		"isometric":
			view.basis = Basis.from_euler(Vector3(-atan(1.0 / sqrt(2.0)), PI / 4.0, 0))
			size = _camera.get_meta("isometric_size")
		"follow":
			view = Transform3D(Basis(Vector3.RIGHT, deg_to_rad(-35)), _player().position + Vector3.UP)
			distance = 6.0
			projection = Camera3D.PROJECTION_PERSPECTIVE
		_:
			return {}
	var caption := ""
	match mode.ui:
		"hud":
			if mode.controls == "character" and "attack" in mode.allowed_actions:
				caption = "Click to attack"
		"map":
			if _label == null:
				return {}
			caption = "Map"
			if mode.controls == "pointer" and "select" in mode.allowed_actions:
				caption += "   ·   Click to select"
		_:
			return {}
	return {"view": view, "distance": distance, "size": size, "projection": projection, "caption": caption}


func _process(_delta: float) -> void:
	if _enabled() and _active.camera == "follow":
		var body := _player()
		if body != null:
			_view.position = body.position + Vector3.UP


func _strength(action: String) -> float:
	return 0.0 if _blocked.has(action) else Input.get_action_strength(action)


func _physics_process(_delta: float) -> void:
	for key in _blocked.keys():
		if not Input.is_action_pressed(key):
			_blocked.erase(key)
	if not _enabled() or not _direct("move"):
		return
	var stick: Vector2
	if not _blocked.is_empty():
		# Mask before combining opposing directions so fresh S works even with stale W.
		stick = Vector2(
			_strength("move_right") - _strength("move_left"),
			_strength("move_down") - _strength("move_up")
		).limit_length()
	else:
		stick = Input.get_vector("move_left", "move_right", "move_up", "move_down")
	if not stick.is_zero_approx():
		_bus.emit_signal(&"module_move_input_3d", stick)


func _unhandled_input(event: InputEvent) -> void:
	for key in _blocked.keys():
		if event.is_action_released(key):
			_blocked.erase(key)
	# Space and the primary button share a Core action. A held key must never
	# swallow a new click. Keyboard auto-repeat is excluded by is_action_pressed.
	if event is InputEventMouseButton and event.is_action("attack"):
		if _mouse_down == event.pressed:
			return
		_mouse_down = event.pressed
	if event.is_action_pressed("pause"):
		if _state.is_game_paused():
			_state.resume_game()
		elif _state.is_game_active():
			_state.pause_game()
		else:
			return
		get_viewport().set_input_as_handled()
		return
	if not _enabled():
		return
	var action := ""
	var position := get_viewport().get_mouse_position()
	if event.is_action_pressed("attack"):
		if event is InputEventMouseButton:
			position = event.position
		if _active.controls == "pointer" and event is InputEventMouseButton:
			action = "select"
		elif _active.controls == "character":
			action = "attack"
	elif event.is_action_pressed("interact"):
		if _use_trigger():
			get_viewport().set_input_as_handled()
			return
		if _direct("interact"):
			action = "interact"
	if not action.is_empty() and action in _active.allowed_actions:
		get_viewport().set_input_as_handled()
		_bus.emit_signal(&"module_mode_action_3d", _active.mode_id, action, position)


func _use_trigger() -> bool:
	# E at a local mode trigger consumes the press before the H06 interaction.
	var routes: Dictionary = _plan.routes.get(_active.mode_id, {})
	var body := _player()
	if body == null:
		return false
	for trigger: String in routes:
		var edge: Dictionary = routes[trigger]
		if edge.action != "interact":
			continue
		var area := body.get_parent().get_node_or_null("Entity_" + trigger) as Area3D
		if area != null and area.overlaps_body(body):
			_bus.emit_signal(&"module_request_mode_3d", edge.target, trigger, "interact", {})
			return true
	return false
