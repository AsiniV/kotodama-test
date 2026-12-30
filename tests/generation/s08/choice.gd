extends SceneTree
## Worker-only observer. Replay real inputs on a private copy of the approved scene.

var events := []


func _initialize() -> void:
	_play.call_deferred()


func _key(code: Key, down: bool) -> void:
	var event := InputEventKey.new()
	event.physical_keycode = code
	event.keycode = code
	event.pressed = down
	Input.parse_input_event(event)
	Input.flush_buffered_events()


func _press(code: Key) -> void:
	_key(code, true)
	_key(code, false)


func _click(point: Vector2) -> void:
	for down in [true, false]:
		var click := InputEventMouseButton.new()
		click.button_index = MOUSE_BUTTON_LEFT
		click.position = point
		click.pressed = down
		Input.parse_input_event(click)
		Input.flush_buffered_events()


func _play() -> void:
	var run: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(OS.get_cmdline_user_args()[0]))
	if change_scene_to_file(ProjectSettings.get_setting("application/run/main_scene")) != OK:
		quit(1)
		return
	while current_scene == null:
		await process_frame
	var bus := root.get_node("SignalBus")
	bus.connect("module_died", func(actor): events.append(actor.get_meta("entity_id")))
	bus.connect("module_dialogue_started", func(id, _npc): events.append(id))
	bus.connect("module_dialogue_choice", func(_id, _node, choice): events.append(choice.next))
	var ui := current_scene.get_node("DialogueUI")
	var robot := get_first_node_in_group("enemy")
	var hero := get_first_node_in_group("player")
	var guide := get_first_node_in_group("interactable") as Node2D
	for i in 5:
		await physics_frame
	var before: int = robot.health
	if run.battle:
		_click(Vector2(480, 270))
	_key(KEY_D, true)
	for i in 100:
		await physics_frame
		if hero.global_position.distance_to(guide.global_position) < 20.0:
			break
	_key(KEY_D, false)
	_press(KEY_E)
	await process_frame
	var answers := []
	for button in ui.get_node("%Choices").get_children():
		answers.append(button.text)
	var question: String = ui.get_node("%Line").text
	await RenderingServer.frame_post_draw
	if run.decline:
		_press(KEY_DOWN)
		await process_frame
	_press(KEY_SPACE)
	await process_frame
	print("S08_CHOICE ", JSON.stringify({"hp": [before, robot.health], "events": events,
		"question": question, "answers": answers, "result": ui.get_node("%Line").text, "visible": ui.visible}))
	unload_current_scene()
	await create_timer(0.2).timeout
	quit()
