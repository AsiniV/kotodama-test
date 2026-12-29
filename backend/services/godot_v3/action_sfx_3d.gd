extends Node
## One pool for the session, outside replaceable zones. Web uses the default Sample path.
const VOICES := 3
const REPEAT_MS := 80
const CUES := {"served": "coin", "exchange": "coin", "damage": "hit", "build": "place"}
const GAIN_DB := {"coin": -4.0, "hit": -1.0, "place": -2.0}

var _sources: Dictionary
var _serial := 0
var _clips := {}
var _voices: Array[AudioStreamPlayer] = []
var _last := {}


func _ready() -> void:
	_sources = JSON.parse_string(FileAccess.get_file_as_string("res://data/world_3d.json")).sfx
	for cue: String in GAIN_DB:
		if _sources.has(cue):
			_clips[cue] = load("res://assets/audio/%s.wav" % cue) as AudioStreamWAV
	for i in VOICES:
		var voice := AudioStreamPlayer.new()
		voice.bus = &"SFX"
		add_child(voice)
		_voices.append(voice)
	get_node("/root/SignalBus").connect(&"module_operation_committed_3d", _confirmed)


func _confirmed(receipt: Dictionary) -> void:
	if not receipt.is_read_only() or receipt.get("serial", 0) <= _serial:
		return
	_serial = receipt.serial
	var cue: String = CUES.get(receipt.action, "")
	var source: String = receipt.source
	if receipt.quantity <= 0 or source not in _sources.get(cue, []):
		return
	var key := cue + ":" + source
	var now := Time.get_ticks_msec()
	if now - _last.get(key, -REPEAT_MS) < REPEAT_MS:
		return
	for voice in _voices:
		if not voice.playing:
			_last[key] = now
			voice.stream = _clips[cue]
			voice.volume_db = GAIN_DB[cue]
			voice.play()
			return


func drain() -> void:
	# A worker route can end on the same tick as a hit. Let the native mixer
	# release its playback before SceneTree.quit(), even with the Dummy driver.
	var pending: Array[WeakRef] = []
	for voice in _voices:
		if voice.playing:
			var playback := voice.get_stream_playback()
			if playback:
				pending.append(weakref(playback))
			voice.stop()
	_voices.clear()
	var deadline := Time.get_ticks_msec() + 2000
	while pending.any(func(ref): return ref.get_ref() != null):
		if Time.get_ticks_msec() >= deadline:
			push_error("SFX playback still live on shutdown")
			break
		await get_tree().process_frame
