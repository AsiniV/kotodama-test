extends AnimatedSprite2D
## Keep tracking motion during a one-shot so its last frame returns to the current pose.

var _locomotion: StringName = &"idle"


func _ready() -> void:
	# Children enter _ready before the body registers its module signals.
	get_parent().ready.connect(_bind_signals)


func _bind_signals() -> void:
	var bus := get_node("/root/SignalBus")
	bus.connect(&"module_motion_changed", _on_motion_changed)
	if sprite_frames.has_animation(&"attack") and bus.has_signal(&"module_attacked"):
		bus.connect(&"module_attacked", _on_attacked)
		animation_finished.connect(_resume_motion)


func _on_motion_changed(player: CharacterBody2D, moving: bool) -> void:
	if player != get_parent():
		return
	_locomotion = &"walk" if moving and sprite_frames.has_animation(&"walk") else &"idle"
	if animation != &"attack":
		_resume_motion()


func _on_attacked(actor: CharacterBody2D) -> void:
	if actor == get_parent():
		stop()
		play(&"attack")


func _resume_motion() -> void:
	play(_locomotion)
