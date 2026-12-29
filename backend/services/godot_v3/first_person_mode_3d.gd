extends "res://scripts/modules/game_mode_manager.gd"
## H05 projects this camera's forward vector onto the floor. Never rotate the body.
const RADIANS_PER_PIXEL := 0.004
const PITCH_LIMIT := deg_to_rad(80.0)

var _web: JavaScriptObject
var _pointer := ""
var _first_person := false


func _ready() -> void:
	if OS.has_feature("web"):
		_web = JavaScriptBridge.get_interface("KotodamaPointer")
	super._ready()


func _release() -> void:
	if _web != null:
		_web.release()
	else:
		Input.mouse_mode = Input.MOUSE_MODE_VISIBLE
	_mouse_down = false


func _exit_tree() -> void:
	if _first_person:
		_release()


func _notification(what: int) -> void:
	if _first_person and what == NOTIFICATION_APPLICATION_FOCUS_OUT:
		_release()
		_clear_input()


func _state_changed(old: int, current: int) -> void:
	if _first_person:
		_release()
	super._state_changed(old, current)


func _activate(next: Dictionary, prepared: Dictionary) -> void:
	if _first_person:
		_release()
	_first_person = next.camera == "first_person"
	_pointer = ""
	_player().visible = not _first_person
	super._activate(next, prepared)
	if _first_person:
		_sync_pointer()
	elif _caption.is_empty():
		_caption = "WASD  Move    ·    E  Interact"
		_show_state()


func _sync_pointer() -> void:
	var status := "locked" if Input.mouse_mode == Input.MOUSE_MODE_CAPTURED else "free"
	if OS.has_feature("web"):
		status = _web.state if _web != null else "denied"
	if status == _pointer:
		return
	# Mask held keys on loss only. The first event after refocus can itself be
	# a fresh movement press, already present in Input when this runs.
	if status == "blurred" or _pointer == "locked":
		_clear_input()
	_pointer = status
	_mouse_down = false
	match status:
		"locked":
			_caption = "Mouse  Look    ·    Esc  Release"
			if _direct("attack"):
				_caption += "    ·    Click  Attack"
		"pending":
			_caption = "Requesting mouse capture…    ·    Esc  Cancel"
		"denied":
			_caption = "Mouse capture blocked    ·    Click to retry"
		_:
			_caption = "Click to look around"
	_caption += "    ·    WASD  Move"
	if _direct("interact"):
		_caption += "    ·    E  Interact"
	print("First person: ", status, " / ", _view.rotation_degrees, " / ", _caption)
	_show_state()


func _physics_process(delta: float) -> void:
	if _first_person:
		_sync_pointer()
		if _pointer == "blurred":
			return
	super._physics_process(delta)


func _process(delta: float) -> void:
	super._process(delta)
	if _first_person and _enabled() and _player() != null:
		_view.position = _player().position + EYE


func _unhandled_input(event: InputEvent) -> void:
	if _first_person and _enabled():
		_sync_pointer()
		if event.is_action_pressed("pause") and _pointer in ["locked", "pending"]:
			_release()
			get_viewport().set_input_as_handled()
			return
		if event is InputEventMouseMotion and _pointer == "locked":
			var motion: Vector2 = event.relative * RADIANS_PER_PIXEL
			var pitch := clampf(_view.rotation.x - motion.y, -PITCH_LIMIT, PITCH_LIMIT)
			_view.rotation = Vector3(pitch, _view.rotation.y - motion.x, 0)
			get_viewport().set_input_as_handled()
			return
		if event is InputEventMouseButton and event.button_index == MOUSE_BUTTON_LEFT \
				and event.pressed and _pointer != "locked":
			# A handled HUD click never arrives here. Consume the gesture before attack.
			if _web != null:
				_web.request()
			elif not OS.has_feature("web"):
				Input.mouse_mode = Input.MOUSE_MODE_CAPTURED
			get_viewport().set_input_as_handled()
			return
	super._unhandled_input(event)
