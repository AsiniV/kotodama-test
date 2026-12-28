extends SceneTree
## Worker only. Exercise the original 2D reader in the same private user:// directory.
const Legacy := preload("res://scripts/bot_player/save_system.gd")
const OLD := '{"version":1,"player":{"position":[13,21],"health":7},"play_time_seconds":42}'


func _initialize() -> void:
	_run.call_deferred()


func _run() -> void:
	var file := FileAccess.open("user://kotodama_save.json", FileAccess.WRITE)
	file.store_string(OLD)
	file.close()
	change_scene_to_file(ProjectSettings.get_setting("application/run/main_scene"))
	while current_scene == null:
		await process_frame
	var world := root.get_node("WorldState")
	var state: Dictionary = world.serialize()
	var path: String = "user://kotodama.ir3." + state.world_id.sha256_text()
	var saved: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(path))
	var payload: Dictionary = JSON.parse_string(saved.payload)
	var reader := Legacy.new()
	var player := Node2D.new()
	root.add_child(reader)
	root.add_child(player)
	player.set_meta("health", 1)
	reader.set_references(player, null, null, null, null)
	var report := {
		"version": saved.version, "project": saved.project_id, "world": saved.world_id,
		"inventory": payload.inventories, "valid": saved.checksum == saved.payload.sha256_text(),
		"unchanged": FileAccess.get_file_as_string("user://kotodama_save.json") == OLD,
		"loaded": reader.load_game(), "health": player.get_meta("health"),
		"position": [player.position.x, player.position.y], "time": reader.play_time_seconds,
	}
	print("H19 ", JSON.stringify(report))
	quit()
