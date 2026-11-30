extends SceneTree

const Zone := preload("res://scripts/modules/interactable.gd")
const Quests := preload("res://scripts/modules/quest_runtime.gd")
const DialogueUI := preload("res://scenes/modules/dialogue_ui.tscn")
const OUTSIDE := Vector2(128, 0)

var interactions := []
var offers := []
var started := []


func _initialize() -> void:
	run.call_deferred()


func make_body(at: Vector2) -> CharacterBody2D:
	var body := CharacterBody2D.new()
	body.position = at
	var shape := CollisionShape2D.new()
	shape.shape = CircleShape2D.new()
	body.add_child(shape)
	root.add_child(body)
	return body


func settle() -> void:
	# Area2D delivers overlap changes on the next physics step.
	await physics_frame
	await physics_frame
	await physics_frame


func run() -> void:
	InputMap.add_action("interact")
	var ir: Dictionary = JSON.parse_string(FileAccess.get_file_as_string("res://golden.json"))
	var entities := {}
	for entity in ir.entities:
		entities[entity.id] = entity.components
	var translation := Translation.new()
	translation.locale = "en"
	for key in ir.localization_table.entries.en:
		translation.add_message(key, ir.localization_table.entries.en[key])
	TranslationServer.add_translation(translation)
	TranslationServer.set_locale("en")

	var bus := Node.new()
	bus.name = "SignalBus"
	root.add_child(bus)
	var quests := Quests.new()
	root.add_child(quests)
	var zone := Zone.new()
	var elder: Dictionary = entities.npc_elder_rowan
	zone.apply_ir_config("npc_elder_rowan", elder)
	root.add_child(zone)
	var ui = DialogueUI.instantiate()
	root.add_child(ui)
	bus.connect("module_interacted", func(id): interactions.append(id))
	bus.connect("module_quest_offered", func(id, giver): offers.append([id, giver]))
	bus.connect("module_quest_started", func(id): started.append(id))
	var prompt: Label = zone.get_node("Prompt")
	make_body(Vector2.ZERO)  # Non-player inside, player outside.
	var player := make_body(OUTSIDE)
	player.add_to_group("player")
	await settle()
	assert(not zone.interact() and not prompt.visible and interactions.is_empty())

	player.position = Vector2.ZERO
	await settle()
	assert(prompt.visible and prompt.text == "Interact with Elder Rowan")
	assert(interactions.is_empty() and not ui.visible)
	var press := InputEventAction.new()
	press.action = "interact"
	press.pressed = true
	root.push_input(press)
	assert(interactions == ["npc_elder_rowan"] and ui.visible)
	assert(ui.get_node("%Line").text == "Dlg Elder Intro N1")
	assert(offers == [["q_find_lantern", "npc_elder_rowan"]])
	assert(started == ["q_find_lantern"] and quests.get_stage_id("q_find_lantern") == "s_talk_elder")
	ui.end_dialogue()
	player.position = OUTSIDE
	await settle()
	assert(not prompt.visible and not zone.interact())

	# A giver alone uses manual input. The runtime owns duplicate and prerequisite checks.
	zone.apply_ir_config("giver", {"quest_giver": {"quest_ids": ["q_find_lantern", "q_light_beacon"]}})
	player.position = Vector2.ZERO
	await settle()
	assert(not prompt.visible and zone.interact() and not ui.visible)
	assert(offers.slice(1) == [["q_find_lantern", "giver"], ["q_light_beacon", "giver"]])
	assert(started == ["q_find_lantern"] and quests.get_stage_id("q_light_beacon") == "")

	for trigger in ["proximity", "pickup"]:
		player.position = OUTSIDE
		await settle()
		zone.apply_ir_config(trigger, {"interactable": {"trigger": trigger}})
		interactions.clear()
		for visit in range(2):
			player.position = Vector2.ZERO
			await settle()
			assert(not zone.interact())
			player.position = OUTSIDE
			await settle()
		assert(interactions == ([trigger, trigger] if trigger == "proximity" else [trigger]))
	assert(offers.size() == 3)
	print("interactable smoke passed")
	quit()
