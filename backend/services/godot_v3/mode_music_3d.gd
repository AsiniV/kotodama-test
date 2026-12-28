extends Button
## Persistent HUD control and two synchronized loops. No commands back into gameplay.
const FADE_SECONDS := 0.8
var _voices: Array[AudioStreamPlayer] = []
var _modes: Dictionary
var _target := -1.0
var _mix := 0.0
var _key: String
var _web: JavaScriptObject


func _ready() -> void:
	var world: Dictionary = JSON.parse_string(FileAccess.get_file_as_string("res://data/world_3d.json"))
	_modes = JSON.parse_string(FileAccess.get_file_as_string("res://data/modes_3d.json")).modes
	_key = "kotodama.ir3." + String(world.world_id).sha256_text() + ".music"
	if OS.has_feature("web"):
		_web = JavaScriptBridge.get_interface("KotodamaSave")
	var key := InputEventKey.new()
	key.physical_keycode = KEY_M
	shortcut = Shortcut.new()
	shortcut.events = [key]
	for theme in ["cafe", "battle"]:
		var clip := load("res://assets/music/%s.wav" % theme) as AudioStreamWAV
		clip.loop_mode = AudioStreamWAV.LOOP_FORWARD
		clip.loop_end = clip.data.size() / 2 # mono PCM16, end in frames
		var voice := AudioStreamPlayer.new()
		voice.stream = clip
		# Web Sample restarts from an ended callback in 4.3. Stream wraps
		# inside the mixer, keeping both tracks on the same sample clock.
		voice.playback_type = AudioServer.PLAYBACK_TYPE_STREAM
		voice.bus = &"Music"
		add_child(voice)
		_voices.append(voice)
	button_pressed = _preference() != "off"
	_apply_preference()
	toggled.connect(_toggle)
	get_node("/root/SignalBus").connect(&"module_mode_changed_3d", _mode_changed)
	set_process_input(OS.has_feature("web"))
	set_process(false)


func _preference() -> String:
	if _web != null:
		return "off" if _web.read(_key) == "off" else "on"
	if FileAccess.file_exists("user://" + _key):
		return FileAccess.get_file_as_string("user://" + _key)
	return "on"


func _toggle(enabled: bool) -> void:
	_apply_preference()
	var value := "on" if enabled else "off"
	if _web != null:
		_web.write(_key, value)
	else:
		var file := FileAccess.open("user://" + _key, FileAccess.WRITE)
		if file:
			file.store_string(value)


func _apply_preference() -> void:
	text = "Music %s   [M]" % ("on" if button_pressed else "off")
	AudioServer.set_bus_mute(AudioServer.get_bus_index(&"Music"), not button_pressed)


func _mode_changed(_previous: String, current: String) -> void:
	if not _modes.has(current):
		return
	var initial := _target < 0.0
	_target = 1.0 if "attack" in _modes[current].allowed_actions else 0.0
	if initial:
		_mix = _target
		_set_gains()
		# Autoplay only in a native game. A scripted SceneTree (worker)
		# owns playback and shutdown of its Dummy mixer.
		if not OS.has_feature("web") and get_tree().get_script() == null:
			_start()
	set_process(_mix != _target)


func _input(event: InputEvent) -> void:
	# Chromium requires user activation. Leave the gesture available to H08.
	if (event is InputEventMouseButton or event is InputEventKey) and event.is_pressed():
		_start()


func _start() -> void:
	set_process_input(false)
	for voice in _voices:
		voice.play()


func _process(delta: float) -> void:
	# Reverse from the current gains on a quick return, without queuing tweens.
	_mix = move_toward(_mix, _target, delta / FADE_SECONDS)
	_set_gains()
	set_process(_mix != _target)


func _set_gains() -> void:
	var angle := _mix * PI / 2
	_voices[0].volume_db = linear_to_db(maxf(0.00001, cos(angle)))
	_voices[1].volume_db = linear_to_db(maxf(0.00001, sin(angle)))
