extends SceneTree
## Worker-only client. Request every change through the public envelope.

var events := []


func _initialize() -> void:
	_run.call_deferred()


func _run() -> void:
	var bus := root.get_node("SignalBus")
	var world := root.get_node("WorldState")
	change_scene_to_file(ProjectSettings.get_setting("application/run/main_scene"))
	while current_scene == null:
		await process_frame
	await physics_frame
	await physics_frame
	var scenario: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(OS.get_cmdline_user_args()[0]))
	var channels := {}
	for channel in bus.get_signal_list():
		if channel.name in scenario.events:
			var args := []
			for arg in channel.args:
				args.append("%s: %s" % [arg.name, type_string(arg.type)])
			channels[channel.name] = args
	bus.connect(&"module_token_granted", func(id, actor, action, token, op): events.append([id, actor, action, token, op]))
	bus.connect(&"module_damaged_3d", func(id, actor, damage, hp): events.append([id, actor, damage, hp]))
	bus.connect(&"module_defeated_3d", func(id, actor, op): events.append([id, actor, op]))
	var results := []
	for request: Dictionary in scenario.requests:
		var before := var_to_bytes(world.serialize())
		var result := {}
		bus.emit_signal(&"module_command_3d", request, result)
		results.append([result, before != var_to_bytes(world.serialize())])
	var state: Dictionary = world.serialize()
	print("H38 ", JSON.stringify({
		"channels": channels, "events": events, "results": results,
		"inventory": state.entities[state.player_id].inventory, "health": state.entities.rival.health,
		"operations": state.applied_operations.keys(),
	}))
	await current_scene.get_node("ActionSFX").drain()
	quit()
