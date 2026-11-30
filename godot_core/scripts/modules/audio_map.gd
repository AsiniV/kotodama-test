extends Node
## One player per request ID, shared by the ambient layers and rectangular zones.

var _occupants := {}
var _zones: Array[Area2D] = []
var _active: Array = []
var _tracks := {}


func _ready() -> void:
	for track: AudioStreamPlayer in $Tracks.get_children():
		_tracks[track.get_meta("audio_id")] = track
		if track.get_meta("loop") and track.stream:
			track.finished.connect(track.play.bind(0.0))
	for zone: Area2D in $Zones.get_children():
		zone.body_entered.connect(_on_body_entered.bind(zone))
		zone.body_exited.connect(_on_body_exited.bind(zone))
	_update_tracks()


func _on_body_entered(body: Node2D, zone: Area2D) -> void:
	if body.is_in_group("player"):
		_occupants[zone] = _occupants.get(zone, 0) + 1
		if _occupants[zone] == 1:
			_zones.append(zone)
			_update_tracks()


func _on_body_exited(body: Node2D, zone: Area2D) -> void:
	if body.is_in_group("player") and _occupants.has(zone):
		_occupants[zone] -= 1
		if _occupants[zone] == 0:
			_occupants.erase(zone)
			_zones.erase(zone)
			_update_tracks()


func _update_tracks() -> void:
	var wanted: Array = []
	var music: String = ""
	for zone in _zones:
		wanted.append_array(zone.get_meta("sfx_ids"))
		var id: String = zone.get_meta("bgm_id")
		if _tracks.has(id) and _tracks[id].stream:
			music = id
	if music != "":
		wanted.append(music)
	for id in get_meta("ambient"):
		if _tracks.has(id) and (music == "" or _tracks[id].bus != &"Music"):
			wanted.append(id)
	for id in _tracks:
		var track: AudioStreamPlayer = _tracks[id]
		if id in wanted and id not in _active and track.stream:
			track.play()
		elif id not in wanted and id in _active:
			track.stop()
	_active = wanted
