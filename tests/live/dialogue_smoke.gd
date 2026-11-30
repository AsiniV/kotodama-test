extends SceneTree

const DialogueUI := preload("res://scenes/modules/dialogue_ui.tscn")

class TestBus extends Node:
	signal module_dialogue_started(dialogue_id: String, npc_id: String)
	signal module_dialogue_ended(dialogue_id: String)

var events := []


func _initialize() -> void:
	run.call_deferred()


func run() -> void:
	var translation := Translation.new()
	translation.locale = "en"
	translation.add_message("dl_guide_greeting", "Welcome.")
	translation.add_message("dl_guide_leave", "Goodbye.")
	translation.add_message("dl_guide_route", "Take the north trail.")
	TranslationServer.add_translation(translation)
	TranslationServer.set_locale("en")

	var bus := TestBus.new()
	bus.name = "SignalBus"
	root.add_child(bus)
	var ui = DialogueUI.instantiate()
	root.add_child(ui)
	bus.module_dialogue_started.connect(func(id, npc): events.append(["started", id, npc]))
	bus.connect("module_dialogue_choice", func(id, node_id, choice):
		events.append(["choice", id, node_id, choice.text_key, choice.get("action")]))
	bus.module_dialogue_ended.connect(func(id): events.append(["ended", id]))
	var line: Label = ui.get_node("%Line")
	var choices: VBoxContainer = ui.get_node("%Choices")
	assert(not ui.visible and not ui.start_dialogue("unknown") and events.is_empty())

	# Open from the bus. The gated choice is hidden, leaving a translated button.
	bus.module_dialogue_started.emit("guide_intro", "guide")
	assert(ui.visible and line.text == "Welcome.")
	assert(not ui.start_dialogue("guide_intro"))
	assert(choices.get_child_count() == 1 and choices.get_child(0).text == "Goodbye.")
	choices.get_child(0).pressed.emit()
	assert(ui.visible and line.text == "dl_guide_farewell")
	choices.get_child(0).pressed.emit()
	assert(not ui.visible and events == [
		["started", "guide_intro", "guide"],
		["choice", "guide_intro", "greeting", "dl_guide_leave", null],
		["ended", "guide_intro"]])

	# Open from the API. The alternate branch carries its action on the same bus.
	events.clear()
	ui.satisfied_requirements = PackedStringArray(["has_item:map"])
	assert(ui.start_dialogue("guide_intro") and choices.get_child_count() == 2)
	choices.get_child(0).pressed.emit()
	assert(ui.visible and line.text == "Take the north trail.")
	choices.get_child(0).pressed.emit()
	assert(not ui.visible and events == [
		["started", "guide_intro", "guide"],
		["choice", "guide_intro", "greeting", "dl_guide_ask_route", "set_flag:route_known:true"],
		["ended", "guide_intro"]])

	# A second bundle from the golden IR uses an explicit END target.
	events.clear()
	assert(ui.start_dialogue("dlg_smith_gossip"))
	choices.get_child(0).pressed.emit()
	assert(not ui.visible and events.size() == 3 and events.back() == ["ended", "dlg_smith_gossip"])
	print("dialogue smoke passed")
	quit()
