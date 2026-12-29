extends Node
## One router for the lifetime of a room. InputManager owns the fixed InputMap.
const Extensions := preload("res://scripts/modules/extension_registry.gd")
signal module_request_mode_3d(mode_id: String, trigger_id: String, action: String, result: Dictionary)
signal module_mode_changed_3d(previous: String, current: String)
signal module_mode_action_3d(mode_id: String, action: String, position: Vector2)
signal module_install_zone_3d(zone: Node3D, spawn: Transform3D, result: Dictionary)
signal module_zone_finished_3d(source: String, target: String, reason: String)
signal module_move_input_3d(stick: Vector2)
signal module_selection_input_3d(event: InputEventMouse, can_attack: bool)
signal module_selection_cancel_3d()
signal module_rotate_build_3d()
signal module_demolish_3d()
signal module_selection_changed_3d(ids: PackedStringArray)
signal module_group_move_3d(ids: PackedStringArray, point: Vector3)
signal module_group_attack_3d(ids: PackedStringArray, target_id: String)
signal module_group_control_3d(body: CharacterBody3D, held: bool, result: Dictionary)
signal module_group_order_changed_3d(order: Dictionary)

const Style := preload("res://scripts/modules/style_3d.gd")
const ZoneCandidate := preload("res://scripts/modules/zone_candidate.gd")
const DIRECTIONS := ["move_left", "move_right", "move_up", "move_down"]
const EYE := Vector3(0, 1.6, 0)

var _bus: Node
var _plan: Dictionary
var _active := {}
var _switching := false
var _blocked := {}
var _mouse_down := false
var _caption := ""
var _cook := ""
var _overview: Transform3D
var _size: float
var _distance: float

@onready var _state := get_node("/root/StateMachine")
@onready var _room := get_parent()
@onready var _camera := get_viewport().get_camera_3d()
@onready var _view := _camera.get_parent() as Node3D
@onready var _label := _room.get_node_or_null("HUD/Mode") as Label
@onready var _tokens := _room.get_node_or_null("HUD/Tokens") as Label
@onready var _inventory := _room.get_node_or_null("HUD/Inventory") as Label
@onready var _order := _room.get_node_or_null("HUD/Order") as Label
@onready var _selection := _room.get_node_or_null("HUD/Selection") as Control
@onready var _construction := _room.get_node_or_null("HUD/Construction") as Control


func _enter_tree() -> void:
	# Player adapters subscribe in _ready, including after H07 body replacement.
	_bus = get_node("/root/SignalBus")
	for channel in get_signal_list():
		if String(channel.name).begins_with("module_") and not _bus.has_signal(channel.name):
			_bus.add_user_signal(channel.name, channel.args)


func _ready() -> void:
	_plan = Extensions.modes()
	_overview = _view.transform
	_size = _camera.size
	_distance = _camera.position.z
	_state.state_changed.connect(_state_changed)
	_bus.connect(&"module_request_mode_3d", _request)
	_bus.connect(&"module_check_interaction_3d", _check_interaction)
	_bus.connect(&"module_check_melee_3d", _check_melee)
	if _room.has_node("HUD/Build"):
		_bus.connect(&"module_check_build_3d", _check_build)
	if _construction != null and _order != null:
		_bus.connect(&"module_selection_changed_3d", func(ids): print("Squad: ", ",".join(ids)))
		_bus.connect(&"module_group_order_changed_3d", func(order): print("Order: ", order.status))
	_bus.connect(&"module_brain_context_3d", _brain_context)
	_bus.connect(&"module_order_3d", _cafe_order)
	var session := {}
	_bus.emit_signal(&"module_session_3d", session)
	if not _switch(_plan.start if session.mode.is_empty() else session.mode):
		push_error("Cannot prepare the initial 3D mode")
	_show_state()


func _player() -> CharacterBody3D:
	return _room.get_node_or_null(_room.get("player_path")) as CharacterBody3D


func _enabled() -> bool:
	return not _switching and not _active.is_empty() and not get_tree().paused and _state.is_game_active()


func _direct(action: String) -> bool:
	return _active.controls == "character" and action in _active.allowed_actions


func _check_interaction(_owner: String, _actor: String, result: Dictionary) -> void:
	result.allowed = _enabled() and _direct("interact")


func _check_build(zone: String, _center: Vector3, _turn: int, result: Dictionary) -> void:
	result.allowed = _enabled() and "build" in _active.allowed_actions \
		and _player() != null and _player().get_parent().get_meta("zone_id") == zone


func _squad_mode() -> bool:
	return _active.camera == "rts" and "attack" in _active.allowed_actions


func _check_melee(actor: String, result: Dictionary) -> void:
	result.allowed = _enabled() and _direct("attack")
	if _enabled() and _squad_mode():
		var body: Node = _room.view_for(actor)
		result.allowed = body != null and body.has_meta("brain")


func _cafe_order(ticket: Dictionary, _paused: bool, _feedback: String) -> void:
	_cook = ticket.get("worker_id", "")


func _brain_context(body: CharacterBody3D, _station: String, result: Dictionary) -> void:
	result.enabled = _enabled()
	result.command = _direct("move")
	result.group = _active.camera == "rts" and "move" in _active.allowed_actions
	result.squad = _squad_mode()
	result.combat = _direct("attack") or (result.squad and body.get_meta("brain") == "enemy")


func _state_changed(_old: int, _new: int) -> void:
	_clear_input()
	_show_state()


func _show_state() -> void:
	if _label == null:
		return
	match _state.get_state_name():
		"GAME_OVER":
			_label.text = "Defeated"
		"PAUSED":
			_label.text = "Paused    ·    Esc to resume"
		_:
			_label.text = _caption


func _clear_input() -> void:
	if _selection != null:
		_bus.emit_signal(&"module_selection_cancel_3d")
	# Do not release or rebind shared Core actions. Wait for neutral in this context.
	_blocked.clear()
	for key in DIRECTIONS:
		if Input.is_action_pressed(key):
			_blocked[key] = true
	# Cancel even a player order already queued for the current physics tick.
	var body := _player()
	if body != null:
		_bus.emit_signal(&"module_desired_move_3d", body, &"player", Vector3.ZERO)


func _routes() -> Dictionary:
	var body := _player()
	if body == null:
		return {}
	var zone_id: String = body.get_parent().get_meta("zone_id")
	return _plan.routes.get(zone_id, {}).get(_active.mode_id, {})


func _request(target: String, trigger: String, action: String, result: Dictionary) -> void:
	result.ok = false
	if not _enabled():
		result.reason = "inactive"
		return
	if not _plan.modes.has(target):
		result.reason = "unknown_mode"
		return
	var routes := _routes()
	var edge: Dictionary = routes.get(trigger, {})
	if edge.is_empty() or edge.target != target or edge.action != action or not _condition_met(edge.condition):
		result.reason = "unavailable"
		return
	if "build" in _plan.modes[target].allowed_actions:
		var rules := {}
		_bus.emit_signal(&"module_read_build_3d", rules)
		if rules.get("locked", false):
			result.reason = "defense_pending"
			if _label != null:
				_label.text = "Defend the gate in RTS before building"
			return
	if edge.has("zone"):
		var body := _player()
		var area := body.get_parent().get_node_or_null("Entity_" + trigger) as Area3D
		if area == null or not area.overlaps_body(body):
			result.reason = "out_of_reach"
			return
		_change_zone(edge, result)
		return
	result.ok = _switch(target)
	result.reason = "ok" if result.ok else "prepare_failed"


func _condition_met(condition: Variant) -> bool:
	if condition is bool:
		return condition
	var result := {}
	if condition.has("resource_id"):
		_bus.emit_signal(&"module_check_resource_3d", condition.resource_id, int(condition.quantity), result)
	else:
		_bus.emit_signal(&"module_check_flag_3d", condition.flag, result)
	return result.get("value", false)


func _switch(target: String) -> bool:
	_switching = true
	_clear_input()
	var next: Dictionary = _plan.modes[target]
	# Stage both views before touching the current camera, UI or routing table.
	# Failure only needs to reopen the previous input context.
	var body := _player()
	var prepared := _prepare(next, _camera, body.position) if body != null else {}
	if prepared.is_empty():
		_switching = false
		return false
	_apply_camera(_camera, prepared)
	_activate(next, prepared)
	_switching = false
	return true


func _change_zone(edge: Dictionary, result: Dictionary) -> void:
	_switching = true
	result.reason = "pending"
	var body := _player()
	var source := body.get_parent()
	var source_id: String = source.get_meta("zone_id")
	body.set_physics_process(false)
	_clear_input()
	# Hold the lock through key repeats, reentrant requests and the completion callbacks.
	await get_tree().process_frame
	var candidate := ZoneCandidate.new()
	var failure: String = await candidate.prepare(_room, body, edge)
	if failure.is_empty():
		if get_tree().paused or not _state.is_game_active() or _player() != body:
			failure = "inactive"
		else:
			failure = _install(candidate, edge.target)
	candidate.discard()
	if failure.is_empty():
		source.free()
		_bus.emit_signal(&"module_level_loaded", edge.zone)
	if is_instance_valid(body):
		_clear_input()
		_bus.emit_signal(&"module_desired_move_3d", body, &"ai", Vector3.ZERO)
		body.set_physics_process(true)
	result.ok = failure.is_empty()
	result.reason = "ok" if result.ok else failure
	_bus.emit_signal(&"module_zone_finished_3d", source_id, edge.zone, result.reason)
	_switching = false


func _install(candidate: ZoneCandidate, target: String) -> String:
	var next: Dictionary = _plan.modes[target]
	var camera := candidate.camera
	var prepared := _prepare(next, camera, candidate.spawn.origin)
	if prepared.is_empty():
		return "context"
	var overview: Transform3D = camera.get_parent().transform
	var size := camera.size
	var distance := camera.position.z
	_apply_camera(camera, prepared)
	# The first-person body is under the lens. Check the point ahead of the eye instead.
	var focus := EYE + Vector3.FORWARD if next.camera == "first_person" else Vector3.UP
	if not camera.is_position_in_frustum(candidate.zone.to_global(candidate.spawn.origin + focus)):
		return "context"

	# This final swap is synchronous. Keep the previous camera and room until WorldState accepts.
	candidate.zone.reparent(_room, false)
	camera.make_current()
	var installed := {}
	if get_viewport().get_camera_3d() == camera:
		_bus.emit_signal(&"module_install_zone_3d", candidate.zone, candidate.spawn, installed)
	if not installed.get("ok", false):
		_camera.make_current()
		candidate.zone.free()
		return "install"
	_camera = camera
	_view = camera.get_parent()
	_overview = overview
	_size = size
	_distance = distance
	_activate(next, prepared)
	return ""


func _apply_camera(camera: Camera3D, prepared: Dictionary) -> void:
	camera.get_parent().transform = prepared.view
	camera.position.z = prepared.distance
	camera.size = prepared.size
	camera.projection = prepared.projection


func _activate(next: Dictionary, prepared: Dictionary) -> void:
	var previous: String = _active.get("mode_id", "")
	_active = next
	Style.apply(_view.get_parent(), next)
	if _selection != null:
		_camera.set_cull_mask_value(2, next.camera != "rts")
		_selection.visible = next.camera == "rts" and (_construction == null or "select" in next.allowed_actions)
		if _construction != null:
			_construction.visible = "build" in next.allowed_actions
	if _tokens != null:
		_tokens.visible = next.ui == "hud"
	if _inventory != null:
		_inventory.visible = next.ui == "hud"
	if _order != null:
		_order.visible = next.ui == "hud"
	if _label != null:
		_label.text = prepared.caption
		if next.ui == "hud" and _inventory != null:
			_label.text = "%s    ·    WASD  Move    ·    E  Interact" % _player().get_parent().get_meta("zone_id").left(24)
			if not prepared.caption.is_empty():
				_label.text += "    ·    " + prepared.caption
		elif next.ui == "hud" and _tokens != null and _plan.modes.has("isometric") and _plan.modes.has("follow"):
			var zone: String = _player().get_parent().get_meta("zone_id")
			_label.text = "%s    ·    WASD  Move    ·    E  Token / Door" % zone.left(24)
			print("Room: ", zone, " / ", next.camera)
		if _construction != null and next.controls == "character" and not _routes().is_empty() \
				and _routes().values().any(func(edge): return "build" in _plan.modes[edge.target].allowed_actions):
			_label.text += "    E  RTS / Build at switches"
		elif _selection != null and next.controls == "character":
			for route: Dictionary in _routes().values():
				if _plan.modes[route.target].camera == "rts":
					var name := "Build" if "build" in _plan.modes[route.target].allowed_actions else "RTS"
					_label.text = (_label.text + "    E  %s at center" % name).strip_edges()
					break
		_caption = _label.text
	_bus.emit_signal(&"module_mode_changed_3d", previous, next.mode_id)


func _prepare(mode: Dictionary, camera: Camera3D, spawn: Vector3) -> Dictionary:
	if mode.controls not in ["character", "pointer"] or _player() == null:
		return {}
	if mode.controls == "character" and "move" in mode.allowed_actions and not _player().has_node("WalkInput"):
		return {}
	if not is_instance_valid(camera) or not camera.is_current():
		return {}
	var view: Transform3D = _overview if camera == _camera else camera.get_parent().transform
	var size := _size if camera == _camera else camera.size
	var distance := _distance if camera == _camera else camera.position.z
	var projection := Camera3D.PROJECTION_ORTHOGONAL
	match mode.camera:
		"rts":
			if _selection == null:
				return {}
			view.basis = Basis(Vector3.RIGHT, -PI / 2.0)
		"overhead":
			pass
		"isometric":
			view.basis = Basis.from_euler(Vector3(-atan(1.0 / sqrt(2.0)), PI / 4.0, 0))
			size = camera.get_meta("isometric_size", 0.0)
			if size <= 0.0:
				return {}
		"follow":
			view = Transform3D(Basis(Vector3.RIGHT, deg_to_rad(-35)), spawn + Vector3.UP)
			distance = 6.0
			projection = Camera3D.PROJECTION_PERSPECTIVE
		"first_person":
			view = Transform3D(Basis.IDENTITY, spawn + EYE)
			distance = 0.0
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
			if mode.camera == "rts":
				caption = "RTS    ·    WASD  Pan    ·    Wheel  Zoom    ·    Click / drag  Select"
				if "build" in mode.allowed_actions:
					caption = "WASD Pan  ·  Wheel Zoom  ·  R Rotate  ·  Click Place  ·  RMB Move / Cancel  ·  Del Sell"
				elif "attack" in mode.allowed_actions:
					caption = "RTS   ·   WASD  Pan   ·   Wheel  Zoom   ·   Drag  Select   ·   Right click  Move / Attack"
				elif "move" in mode.allowed_actions:
					caption += "    ·    Right click  Move"
				caption += "    ·    E  Return"
		_:
			return {}
	return {"view": view, "distance": distance, "size": size, "projection": projection, "caption": caption}


func _process(_delta: float) -> void:
	# GUI controls can consume a release after a world press.
	if _selection != null and _mouse_down and not Input.is_mouse_button_pressed(MOUSE_BUTTON_LEFT):
		_mouse_down = false
		_bus.emit_signal(&"module_selection_cancel_3d")
	if _enabled() and _active.camera == "follow":
		var body := _player()
		if body != null:
			_view.position = body.position + Vector3.UP


func _strength(action: String) -> float:
	return 0.0 if _blocked.has(action) else Input.get_action_strength(action)


func _physics_process(delta: float) -> void:
	for key in _blocked.keys():
		if not Input.is_action_pressed(key):
			_blocked.erase(key)
	if not _enabled() or (not _direct("move") and _active.camera != "rts"):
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
	if stick.is_zero_approx():
		return
	if _active.camera == "rts":
		# Pan in the room's local XZ plane, including in yawed rooms.
		var floor_shape := _view.get_parent().get_node("Floor/Collision") as CollisionShape3D
		var half: Vector3 = floor_shape.shape.size * 0.5
		var point := _view.position + Vector3(stick.x, 0, stick.y) * _camera.size * delta
		_view.position = Vector3(clampf(point.x, -half.x, half.x), point.y, clampf(point.z, -half.z, half.z))
	else:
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
	if "build" in _active.allowed_actions and event is InputEventKey and event.physical_keycode in [KEY_R, KEY_DELETE]:
		if event.pressed and not event.echo:
			_bus.emit_signal(&"module_rotate_build_3d" if event.physical_keycode == KEY_R else &"module_demolish_3d")
		get_viewport().set_input_as_handled()
		return
	if _active.camera == "rts" and event is InputEventMouse:
		get_viewport().set_input_as_handled()
		if event is InputEventMouseButton and event.button_index == MOUSE_BUTTON_RIGHT:
			if "move" not in _active.allowed_actions and "build" not in _active.allowed_actions:
				return
		_bus.emit_signal(&"module_selection_input_3d", event, _squad_mode())
		return
	if event is InputEventMouseButton and event.pressed and event.button_index == MOUSE_BUTTON_RIGHT:
		if _direct("move"):
			_order_worker(event.position)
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


func _order_worker(screen: Vector2) -> void:
	var zone := _player().get_parent() as Node3D
	var actor := _room.view_for(_cook) as CharacterBody3D
	if actor == null or not actor.can_process():
		return
	var floor_plane := Plane(Vector3.UP, zone.global_position.y)
	var point = floor_plane.intersects_ray(_camera.project_ray_origin(screen), _camera.project_ray_normal(screen))
	if point != null:
		get_viewport().set_input_as_handled()
		_bus.emit_signal(&"module_navigate_3d", actor, point)


func _use_trigger() -> bool:
	# E at a mode trigger or door consumes the press before the H06 interaction.
	var routes := _routes()
	var body := _player()
	if body == null:
		return false
	for trigger: String in routes:
		var edge: Dictionary = routes[trigger]
		if edge.action != "interact":
			continue
		# RTS has no direct movement. Its local return must still work if the
		# player has left the trigger, e.g. after restoring a saved position.
		if _active.camera == "rts":
			if edge.has("zone") or not is_same(edge.condition, true) or _plan.modes[edge.target].controls != "character":
				continue
			_bus.emit_signal(&"module_request_mode_3d", edge.target, trigger, "interact", {})
			return true
		var area := body.get_parent().get_node_or_null("Entity_" + trigger) as Area3D
		if area != null and area.overlaps_body(body):
			_bus.emit_signal(&"module_request_mode_3d", edge.target, trigger, "interact", {})
			return true
	return false
