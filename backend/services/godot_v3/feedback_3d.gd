extends Node2D
## Session view. A single CanvasItem draws every popup and burst in Compatibility/WebGL 2.
enum Effects { FULL, STEADY, OFF }
const Style := preload("res://scripts/modules/style_3d.gd")
const CAPACITY := 6
const FLASH := 0.20
const BURST := 0.46
const POPUP := 0.72
const INK := Color("111929")
const GOLD := Color("ffdb58")
const IMPACT := Color("ff846f")
const SPARK := Color("63ffdf")

class Slot:
	var id := ""
	var age := 0.0
	var point: Vector3
	var text: String
	var color: Color
	var meshes := {} # Instance -> original override, including H33 paints on GLB parts.

	func restore(flash: Material) -> void:
		for mesh in meshes:
			if is_instance_valid(mesh) and mesh.material_override == flash:
				mesh.material_override = meshes[mesh]
		meshes.clear()


var _world: Dictionary
var _pool: Array[Slot] = []
var _flash: Material
var _serial := 0
var _next := 0
var _effects: int = Effects.FULL


func _ready() -> void:
	_world = JSON.parse_string(FileAccess.get_file_as_string("res://data/world_3d.json"))
	# Reuse H33's active shader (or its basic fallback) even on the first Web hit.
	_flash = Style.paint("Cream")
	for i in CAPACITY:
		_pool.append(Slot.new())
	if OS.has_feature("web"):
		var window := JavaScriptBridge.get_interface("window")
		if window.matchMedia("(prefers-reduced-motion: reduce)").matches:
			_effects = Effects.STEADY
	var bus := get_node("/root/SignalBus")
	bus.connect(&"module_operation_committed_3d", _confirmed)
	bus.connect(&"module_level_loaded", _clear)
	set_process(false)


func _unhandled_key_input(event: InputEvent) -> void:
	if event is InputEventKey and event.physical_keycode == KEY_V and event.pressed and not event.echo:
		_effects = (_effects + 1) % Effects.size()
		_clear("")


func _exit_tree() -> void:
	_clear("")


func _clear(_zone: String) -> void:
	for slot in _pool:
		slot.restore(_flash)
		slot.id = ""
	set_process(false)
	queue_redraw()


func _income(receipt: Dictionary) -> String:
	if receipt.source not in _world.sfx.get("coin", []) or receipt.target != _world.player_id:
		return ""
	var price := {}
	var grant: Dictionary
	if receipt.action == "served":
		grant = _world.order.payment
		var follow: Dictionary = _world.order.get("follow_up", {})
		if not follow.is_empty() and receipt.operation_id == "order:%s:served" % follow.order_id:
			grant = follow.payment
	else:
		var rule: Dictionary = _world.entities[receipt.source].exchange
		price = rule.price
		grant = rule.grant
	var parts := PackedStringArray()
	for id: String in grant:
		var gain := (int(grant[id]) - int(price.get(id, 0))) * int(receipt.quantity)
		if _world.resources[id] == "currency" and gain > 0:
			parts.append("+%d %s" % [gain, id.left(16)])
	return "   ".join(parts)


func _confirmed(receipt: Dictionary) -> void:
	if not receipt.is_read_only() or receipt.get("serial", 0) <= _serial:
		return
	_serial = receipt.serial
	if _effects == Effects.OFF or receipt.quantity <= 0:
		return
	var room := get_parent()
	var body: Node3D
	var text := ""
	var color := GOLD
	match receipt.action:
		"exchange", "served":
			text = _income(receipt)
			if text.is_empty():
				return
			body = room.view_for(receipt.source)
		"damage":
			if receipt.source not in _world.sfx.get("hit", []):
				return
			body = room.view_for(receipt.target)
			color = IMPACT
			text = "-%d" % receipt.quantity
		"build":
			if receipt.source not in _world.sfx.get("place", []):
				return
			var zone := room.get_node(room.player_path).get_parent()
			for child in zone.get_children():
				if child.get_meta("instance_id", "") == receipt.target:
					body = child
					break
			color = SPARK
		_:
			return
	if body == null:
		return
	var slot := _pool[_next]
	_next = (_next + 1) % CAPACITY
	slot.restore(_flash)
	slot.id = receipt.operation_id
	slot.point = body.global_position + Vector3.UP
	slot.age = 0.0
	slot.color = color
	slot.text = text
	if color == IMPACT:
		# Never edit H33's shared paints. Transfer overlapping flashes to the latest hit.
		for mesh: MeshInstance3D in body.find_children("*", "MeshInstance3D", true, false):
			for old in _pool:
				if old != slot and old.meshes.has(mesh):
					old.restore(_flash)
			slot.meshes[mesh] = mesh.material_override
			mesh.material_override = _flash
	set_process(true)
	queue_redraw()


func _process(delta: float) -> void:
	var active := false
	for slot in _pool:
		if slot.id.is_empty():
			continue
		slot.age += delta
		if not slot.meshes.is_empty() and slot.age >= FLASH:
			slot.restore(_flash)
		if slot.age >= (BURST if slot.color == SPARK else POPUP):
			slot.id = ""
		else:
			active = true
	set_process(active)
	queue_redraw()


func _draw() -> void:
	var camera := get_viewport().get_camera_3d()
	if camera == null:
		return
	var font := ThemeDB.fallback_font
	var mode: String = ["FX on", "FX steady", "FX off"][_effects]
	var hint := Vector2(get_viewport_rect().size.x - 154, 80)
	draw_string_outline(font, hint, mode + "  [V]", HORIZONTAL_ALIGNMENT_CENTER, 126, 16, 5, INK)
	draw_string(font, hint, mode + "  [V]", HORIZONTAL_ALIGNMENT_CENTER, 126, 16)
	for slot in _pool:
		if slot.id.is_empty() or camera.is_position_behind(slot.point):
			continue
		var point := camera.unproject_position(slot.point)
		var steady := _effects == Effects.STEADY
		if slot.color == SPARK:
			var t := slot.age / BURST
			var radius := 53.0 if steady else 25.0 + 48.0 * t
			for i in 12:
				var ray := Vector2.from_angle(i * TAU / 12)
				draw_line(point + ray * radius, point + ray * (radius + 14), Color(SPARK, 1 - t * t), 4, true)
			continue
		point.y -= (82 if slot.color == GOLD else 56) + (0.0 if steady else 42 * slot.age)
		# Only the number shakes. Never offset the camera, aim ray or body.
		if not steady and slot.color == IMPACT and slot.age < FLASH:
			point.x += sin(slot.age * 85) * 4 * (1 - slot.age / FLASH)
		point.x -= font.get_string_size(slot.text, HORIZONTAL_ALIGNMENT_LEFT, -1, 28).x / 2
		var alpha := minf(1, (POPUP - slot.age) * 6)
		draw_string_outline(font, point, slot.text, HORIZONTAL_ALIGNMENT_LEFT, -1, 28, 8, Color(INK, alpha))
		draw_string(font, point, slot.text, HORIZONTAL_ALIGNMENT_LEFT, -1, 28, Color(slot.color, alpha))
