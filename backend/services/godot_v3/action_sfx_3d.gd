extends Node
## One pool for the session, outside replaceable zones. Web uses the default Sample path.
const VOICES := 3
const REPEAT_MS := 80
const GAIN_DB := {"coin": -4.0, "hit": -1.0, "place": -2.0}

var _world: Dictionary
var _clips := {}
var _voices: Array[AudioStreamPlayer] = []
var _last := {}


func _ready() -> void:
	_world = JSON.parse_string(FileAccess.get_file_as_string("res://data/world_3d.json"))
	for cue: String in GAIN_DB:
		if _world.sfx.has(cue):
			_clips[cue] = load("res://assets/audio/%s.wav" % cue) as AudioStreamWAV
	for i in VOICES:
		var voice := AudioStreamPlayer.new()
		voice.bus = &"SFX"
		add_child(voice)
		_voices.append(voice)
	var bus := get_node("/root/SignalBus")
	if _clips.has("coin"):
		bus.connect(&"module_order_action_3d", _order)
		bus.connect(&"module_exchanged_3d", _exchange)
	if _clips.has("hit"):
		bus.connect(&"module_damaged_3d", _damage)
	if _clips.has("place"):
		bus.connect(&"module_built_3d", _built)


func _order(owner: String, actor: String, operation: String) -> void:
	var ticket: Dictionary = _world.get("order", {})
	if actor == _world.player_id and owner == ticket.get("customer_id") \
			and operation == "order:%s:served" % ticket.order_id:
		_play("coin", owner)


func _exchange(owner: String, actor: String, operation: String) -> void:
	if actor == _world.player_id and _world.entities.get(owner, {}).has("exchange") \
			and operation.begins_with("exchange:%s:" % owner):
		_play("coin", owner)


func _damage(target: String, actor: String, damage: int, health: int) -> void:
	var victim: Dictionary = _world.entities.get(target, {}).get("combat", {})
	var attacker: Dictionary = _world.entities.get(actor, {}).get("combat", {})
	if damage > 0 and health >= 0 and not victim.is_empty() and victim.team != attacker.get("team"):
		_play("hit", actor)


func _built(record: Dictionary) -> void:
	if record.get("action") == "build" and record.get("actor_id") == _world.player_id \
			and record.get("zone_id") == _world.build.zone_id:
		_play("place", record.get("object_id", ""))


func _play(cue: String, source: String) -> void:
	if source not in _world.sfx[cue]:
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
