extends Area2D
## Attach to an entity's child Area2D and pass its IR id and EntityComponents.

signal module_interacted(entity_id: String)
signal module_dialogue_started(dialogue_id: String, npc_id: String)
signal module_quest_offered(quest_id: String, giver_id: String)

const RADIUS := 32.0

var _entity_id := ""
var _trigger := ""
var _prompt_key := ""
var _dialogue_id := ""
var _quest_ids := PackedStringArray()
var _players: Array[Node2D] = []
var _prompt: Label


func apply_ir_config(id: String, components: Dictionary) -> void:
	_entity_id = id
	var giver: Variant = components.get("quest_giver")
	_quest_ids = PackedStringArray(giver.get("quest_ids", [])) if giver is Dictionary else PackedStringArray()
	var interaction: Variant = components.get("interactable")
	_trigger = "interact" if not _quest_ids.is_empty() else ""
	_prompt_key = ""
	_dialogue_id = ""
	if interaction is Dictionary:
		_trigger = interaction.get("trigger", "interact")
		if interaction.get("prompt_key"):
			_prompt_key = interaction.prompt_key
		if interaction.get("dialogue_id"):
			_dialogue_id = interaction.dialogue_id
	_update_prompt()


func _ready() -> void:
	add_to_group("interactable")
	var circle := CircleShape2D.new()
	circle.radius = RADIUS
	var collider := CollisionShape2D.new()
	collider.shape = circle
	add_child(collider)
	_prompt = Label.new()
	_prompt.name = "Prompt"
	_prompt.position.y = -RADIUS - _prompt.get_line_height()
	_prompt.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(_prompt)
	_update_prompt()
	body_entered.connect(_on_body_entered)
	body_exited.connect(_on_body_exited)

	var bus := get_node_or_null("/root/SignalBus")
	if bus == null:
		push_warning("Interactable: SignalBus is unavailable")
		return
	for channel in get_signal_list():
		if not String(channel.name).begins_with("module_"):
			continue
		if not bus.has_signal(channel.name):
			bus.add_user_signal(channel.name, channel.args)
		Signal(self, channel.name).connect(Signal(bus, channel.name).emit)


func _notification(what: int) -> void:
	if what == NOTIFICATION_TRANSLATION_CHANGED:
		_update_prompt()


func _update_prompt() -> void:
	if not is_instance_valid(_prompt):
		return
	_prompt.visible = _trigger != "" and _prompt_key != "" and not _players.is_empty()
	if _prompt.visible:
		_prompt.text = tr(_prompt_key)


func _on_body_entered(body: Node2D) -> void:
	if not body.is_in_group("player"):
		return
	_players.append(body)
	if _trigger in ["proximity", "pickup"]:
		_activate()
	_update_prompt()


func _on_body_exited(body: Node2D) -> void:
	_players.erase(body)
	_update_prompt()


func _unhandled_input(event: InputEvent) -> void:
	if event.is_action_pressed("interact") and interact():
		get_viewport().set_input_as_handled()


## Also used by the bot player. Manual interaction always requires a player in range.
func interact() -> bool:
	if _trigger != "interact" or _players.is_empty():
		return false
	_activate()
	return true


func _activate() -> void:
	if _trigger == "pickup":
		_trigger = ""  # Consume the zone before notifying listeners.
	module_interacted.emit(_entity_id)
	if _dialogue_id != "":
		module_dialogue_started.emit(_dialogue_id, _entity_id)
	for quest_id in _quest_ids:
		module_quest_offered.emit(quest_id, _entity_id)
