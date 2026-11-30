extends CanvasLayer
## Instance dialogue_ui.tscn once. Start a tree by ID or via the global started signal.

signal module_dialogue_started(dialogue_id: String, npc_id: String)
signal module_dialogue_choice(dialogue_id: String, node_id: String, choice: Dictionary)
signal module_dialogue_ended(dialogue_id: String)

const DIALOGUE_DIR := "res://data/dialogues"
const END_TARGETS := ["", "END", "end"]

## Requirement tokens supplied by the game, e.g. "has_item:map" or "flag:met_guide".
@export var satisfied_requirements := PackedStringArray()

@onready var _speaker: Label = %Speaker
@onready var _line: Label = %Line
@onready var _choices: VBoxContainer = %Choices

var _trees: Dictionary = {}
var _dialogue_id := ""
var _node_id := ""


func _ready() -> void:
	hide()
	_load_dialogues()
	var bus := get_node_or_null("/root/SignalBus")
	if bus == null:
		push_warning("Dialogue: SignalBus is unavailable")
		return
	for channel in get_signal_list():
		if channel.name not in [&"module_dialogue_started", &"module_dialogue_choice", &"module_dialogue_ended"]:
			continue
		if not bus.has_signal(channel.name):
			bus.add_user_signal(channel.name, channel.args)
		Signal(self, channel.name).connect(Signal(bus, channel.name).emit)
	bus.connect(&"module_dialogue_started", _on_bus_started)


func _load_dialogues() -> void:
	var directory := DirAccess.open(DIALOGUE_DIR)
	if directory == null:
		return
	for filename in directory.get_files():
		if filename.get_extension().to_lower() != "json":
			continue
		var path := DIALOGUE_DIR.path_join(filename)
		var data: Variant = JSON.parse_string(FileAccess.get_file_as_string(path))
		if not data is Dictionary or not data.get("dialogues") is Array:
			push_warning("Dialogue: expected a DialogueTreeList in %s" % path)
			continue
		for tree in data.dialogues:
			if not tree is Dictionary or not _index_tree(tree):
				push_warning("Dialogue: skipped an invalid or duplicate tree in %s" % path)


func _index_tree(tree: Dictionary) -> bool:
	var id: Variant = tree.get("dialogue_id")
	if not id is String or id == "" or _trees.has(id) or not tree.get("npc_id") is String:
		return false
	if not tree.get("nodes") is Array or tree.nodes.is_empty():
		return false
	var nodes := {}
	for node in tree.nodes:
		if not node is Dictionary or not node.get("id") is String or nodes.has(node.id):
			return false
		if not node.get("speaker") is String or not node.get("text_key") is String or not node.get("choices") is Array:
			return false
		nodes[node.id] = node
	for node in tree.nodes:
		for choice in node.choices:
			if not choice is Dictionary or not choice.get("text_key") is String or not choice.get("next") is String:
				return false
			if not nodes.has(choice.next) and choice.next not in END_TARGETS:
				return false
	_trees[id] = {"npc_id": tree.npc_id, "first": tree.nodes[0].id, "nodes": nodes}
	return true


func start_dialogue(dialogue_id: String) -> bool:
	if not _open_dialogue(dialogue_id):
		return false
	module_dialogue_started.emit(dialogue_id, _trees[dialogue_id].npc_id)
	return true


func _on_bus_started(dialogue_id: String, _npc_id: String) -> void:
	_open_dialogue(dialogue_id)


func _open_dialogue(dialogue_id: String) -> bool:
	if _dialogue_id != "" or not _trees.has(dialogue_id):
		return false
	_dialogue_id = dialogue_id
	show()
	_show_node(_trees[dialogue_id].first)
	return true


func _show_node(node_id: String) -> void:
	_clear_choices()
	_node_id = node_id
	var node: Dictionary = _trees[_dialogue_id].nodes[node_id]
	_speaker.text = tr(node.speaker)
	_line.text = tr(node.text_key)
	for choice in node.choices:
		var requirement: Variant = choice.get("requires")
		if requirement and requirement not in satisfied_requirements:
			continue
		var button := Button.new()
		button.text = tr(choice.text_key)
		button.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		button.pressed.connect(_select_choice.bind(choice, button), CONNECT_ONE_SHOT)
		_choices.add_child(button)
	if _choices.get_child_count() == 0:
		var close_button := Button.new()
		close_button.text = tr("Close")
		close_button.pressed.connect(end_dialogue, CONNECT_ONE_SHOT)
		_choices.add_child(close_button)
	_choices.get_child(0).grab_focus()


func _select_choice(choice: Dictionary, button: Button) -> void:
	module_dialogue_choice.emit(_dialogue_id, _node_id, choice.duplicate(true))
	# A signal listener may have closed the dialogue while handling the action.
	if button.get_parent() != _choices:
		return
	if _trees[_dialogue_id].nodes.has(choice.next):
		_show_node(choice.next)
	else:
		end_dialogue()


func end_dialogue() -> void:
	if _dialogue_id == "":
		return
	var finished_id := _dialogue_id
	_dialogue_id = ""
	_clear_choices()
	hide()
	module_dialogue_ended.emit(finished_id)


func _clear_choices() -> void:
	for button in _choices.get_children():
		_choices.remove_child(button)
		button.queue_free()
