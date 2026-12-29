extends RefCounted
## Local storage only. The previous slot is updated exclusively from a validated primary.
const VERSION := 2
const UNAVAILABLE := "Local storage unavailable. Progress will not be saved."
const MAX_BYTES := 4 * 1024 * 1024

var status := "new"
var message := ""
var _key: String
var _id: String
var _web: JavaScriptObject
var _flush: JavaScriptObject
var _last := ""
var _payload := ""
var _locked := false
var _revision := ""


func _stop(reason: String, notice: String) -> void:
	_locked = true
	status = reason
	message = notice
	# A second profile may have a different save, or storage may have filled
	# since the worker checked the copy. Leave both base slots untouched.
	if not _revision.is_empty() and OS.has_feature("web"):
		var location := JavaScriptBridge.get_interface("location")
		if location != null and String(location.pathname).begins_with("/games/"):
			location.replace("../previous/" + _id + "_web.html")


func _read(key: String) -> String:
	if _web != null:
		var value = _web.read(key)
		if value is String:
			return value
		_stop("unavailable", UNAVAILABLE)
		return ""
	var path := "user://" + key
	if not FileAccess.file_exists(path):
		return ""
	var file := FileAccess.open(path, FileAccess.READ)
	if file == null:
		_stop("unavailable", UNAVAILABLE)
		return ""
	if file.get_length() > MAX_BYTES:
		return "invalid"
	return file.get_as_text()


func _write(key: String, text: String) -> bool:
	if _web != null:
		return _web.write(key, text)
	var path := "user://" + key
	var temp := path + ".tmp"
	var file := FileAccess.open(temp, FileAccess.WRITE)
	if file == null:
		return false
	file.store_string(text)
	file.close()
	return FileAccess.get_file_as_string(temp) == text and DirAccess.rename_absolute(temp, path) == OK


func open(world_id: String, flush: Callable, decode: Callable, revision := "", parents: Array = []) -> Dictionary:
	_id = world_id
	_revision = revision
	var base := "kotodama.ir3." + _id.sha256_text()
	_key = base if revision.is_empty() else base + "." + revision
	if OS.has_feature("web"):
		_web = JavaScriptBridge.get_interface("KotodamaSave")
		_flush = JavaScriptBridge.create_callback(func(_args): flush.call())
		if _web == null or not _web.open(_key, _flush):
			_stop("unavailable", UNAVAILABLE)
			return {}

	# Fork once. An existing revision (including a corrupt one) never silently
	# restarts from the original journal. The old primary and backup stay paired.
	var restored := _restore(_key, decode)
	if _key == base or status != "new":
		return restored
	for parent: String in parents:
		restored = _restore(base + "." + parent, decode)
		if status != "new":
			return restored
	return _restore(base, decode)


func check_copy(world_id: String, raw: String, decode: Callable) -> Dictionary:
	_id = world_id
	return _restore("", decode, raw)


func _restore(source: String, decode: Callable, copy := "") -> Dictionary:
	var damaged := false
	for slot in ([source] if source.is_empty() else [source, source + ".previous"]):
		var raw := copy if source.is_empty() else _read(slot)
		if _locked:
			return {}
		if raw.is_empty():
			continue
		damaged = true
		var envelope := JSON.new()
		if raw.length() > MAX_BYTES or envelope.parse(raw) != OK or not envelope.data is Dictionary:
			continue
		var doc: Dictionary = envelope.data
		var version = doc.get("version")
		if not version is float:
			continue
		if version > VERSION:
			_stop("newer", "Save needs a newer game version. Autosave disabled.")
			return {}
		# Missing or malformed fields are corruption. A well-formed foreign ID
		# instead locks this session so that it cannot overwrite another world.
		if not doc.get("world_id") is String or not doc.get("project_id", _id) is String:
			continue
		if doc.world_id != _id or doc.get("project_id", _id) != _id:
			_stop("foreign", "Save belongs to another world. Autosave disabled.")
			return {}
		var data := JSON.new()
		if version == VERSION:
			if not doc.has("project_id") or not doc.get("payload") is String \
					or not is_same(doc.get("checksum"), doc.payload.sha256_text()) or data.parse(doc.payload) != OK:
				continue
		elif version == 1:
			# H07 serialized a plain WorldState snapshot. It had no persistent file of its own.
			data.data = doc
		else:
			continue
		if not data.data is Dictionary:
			continue
		var restored: Dictionary = decode.call(data.data, int(version))
		if restored.is_empty():
			continue
		status = "loaded"
		if slot != source:
			status = "recovered"
			message = "Recovered the previous save."
		elif version == 1:
			status = "migrated"
			_last = raw
		elif source == _key:
			_last = raw
			_payload = doc.payload
		return restored
	if damaged:
		_stop("invalid", "No compatible save found. Autosave disabled.")
	return {}


static func envelope(world_id: String, payload: String) -> String:
	return JSON.stringify({
		"version": VERSION, "project_id": world_id, "world_id": world_id,
		"payload": payload, "checksum": payload.sha256_text(),
	})


func save(data: Dictionary) -> void:
	if _locked:
		return
	var payload := JSON.stringify(data, "", false, true)
	if payload == _payload:
		return
	var raw := envelope(_id, payload)
	if raw.to_utf8_buffer().size() > MAX_BYTES or (not _last.is_empty() and not _write(_key + ".previous", _last)) \
			or not _write(_key, raw):
		_stop("unavailable", UNAVAILABLE)
		return
	_last = raw
	_payload = payload
