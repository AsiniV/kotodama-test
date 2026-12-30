extends RefCounted
## Ink is the default palette and the fallback for every unprofiled role.
const PALETTE := {
	"Floor": Color("303e56"), "Courtyard": Color("303e56"), "Yard": Color("254c51"),
	"Ink": Color("182639"), "Wall": Color("596885"), "Glass": Color("82bdcf14"), "Steel": Color("425678"),
	"Player": Color("ffae34"), "Actor": Color("ff563f"), "Ally": Color("459fff"),
	"Neutral": Color("c49bea"), "Trigger": Color("6cf4c68f"), "Pad": Color("6cf4c6"), "Static": Color("8099bd"),
	"Station": Color("e49a50"), "Oak": Color("844535"), "Cream": Color("fff3cd"),
	"Tool": Color("44dbe9"), "Parcel": Color("ef3968"), "Ribbon": Color("ffe461"),
}
const MODEL_COLORS := ["Station", "Oak", "Tool", "Parcel", "Ribbon", "Player", "Steel",
	"Cream", "Ally", "Actor", "Neutral", "Static", "Pad"]
const EFFECT := "res://scripts/modules/ink.gdshader"
# A 10 cm mark spans at least two pixels at the H27 far RTS zoom (540 px / 23.3 m).
const DETAIL := 0.10
static var _paints := {}
static var _shader: Shader
static var _natural: RefCounted
const PROFILE := "res://data/materials_3d.json"
const NATURAL := "res://scripts/modules/natural_3d.gd"


static func _effect() -> Shader:
	# The scene has no hard dependency on the effect. The browser's high-contrast
	# preference also gives a user with a broken driver a shader-free restart.
	if DisplayServer.get_name() == "headless" or not ResourceLoader.exists(EFFECT):
		return null
	if OS.has_feature("web") and JavaScriptBridge.get_interface("window").matchMedia("(prefers-contrast: more)").matches:
		return null
	var shader := load(EFFECT) as Shader
	if shader != null:
		for uniform in shader.get_shader_uniform_list():
			if uniform.name == "pigment":
				return shader
	return null


static func _setup() -> void:
	if _shader != null or not _paints.is_empty():
		return
	_shader = _effect()
	print("Style3D: ", "ink" if _shader != null else "basic")
	if _shader != null and FileAccess.file_exists(PROFILE) and ResourceLoader.exists(NATURAL):
		_natural = load(NATURAL).new(JSON.parse_string(FileAccess.get_file_as_string(PROFILE)))


static func paint(key: String, entity: String = "") -> Material:
	_setup()
	if _natural != null:
		var surface: Material = _natural.prop(key, entity)
		if surface != null:
			return surface
	return _ink(key)


static func _ink(key: String) -> Material:
	if _paints.has(key):
		return _paints[key]
	var color: Color = PALETTE[key]
	if _shader == null or color.a < 1:
		var basic := StandardMaterial3D.new()
		basic.albedo_color = color
		basic.roughness = 1.0
		if color.a < 1:
			basic.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		else:
			basic.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		_paints[key] = basic
	else:
		var ink := ShaderMaterial.new()
		ink.shader = _shader
		ink.set_shader_parameter("pigment", color)
		ink.set_shader_parameter("yard", PALETTE.Yard)
		ink.set_shader_parameter("planks", key == "Station")
		ink.set_shader_parameter("grid", key in ["Floor", "Courtyard"])
		ink.set_shader_parameter("courtyard", key == "Courtyard")
		_paints[key] = ink
	return _paints[key]


static func model_paint(color: Color, entity: String, index: int) -> Material:
	_setup()
	if _natural != null:
		var surface: Material = _natural.model(entity, index)
		if surface != null:
			return surface
	# Quantize the validated GLB albedo once per part, without touching its cached resource.
	var closest := ""
	var distance := INF
	var point := Vector3(color.r, color.g, color.b)
	for key: String in MODEL_COLORS:
		var chip: Color = PALETTE[key]
		var d := point.distance_squared_to(Vector3(chip.r, chip.g, chip.b))
		if d < distance:
			distance = d
			closest = key
	return _ink(closest)


static func _detail(parent: MeshInstance3D, at: Vector3, size: Vector3, key: String) -> void:
	var box := BoxMesh.new()
	box.size = size
	box.material = paint(key, parent.get_parent().get_meta("entity_id", ""))
	var mark := MeshInstance3D.new()
	mark.mesh = box
	mark.position = at
	parent.add_child(mark)


static func _dress(visual: MeshInstance3D) -> void:
	var key: String = visual.mesh.get_meta("paint")
	# Identical primitive meshes can belong to differently painted props.
	var entity: String = visual.get_parent().get_meta("entity_id", "")
	visual.material_override = paint(key, entity)
	# Chunky landmarks survive a top view: twin horns, a crew peak and a gold brim.
	if visual.mesh is CapsuleMesh:
		for side in [-1, 1]:
			_detail(visual, Vector3(side * 0.13, 0.50, 0.32), Vector3(DETAIL, 0.14, 0.11), "Ink")
	match key:
		"Actor":
			for side in [-1, 1]:
				_detail(visual, Vector3(side * 0.28, 0.78, 0), Vector3(0.16, 0.42, 0.18), "Cream")
		"Ally":
			_detail(visual, Vector3(0, 0.75, 0.22), Vector3(0.53, DETAIL, 0.46), "Tool")
		"Player":
			var brim := CylinderMesh.new()
			brim.top_radius = 0.44
			brim.bottom_radius = 0.44
			brim.height = DETAIL
			brim.radial_segments = 12
			brim.material = paint("Ribbon")
			var hat := MeshInstance3D.new()
			hat.mesh = brim
			hat.position.y = 0.68
			visual.add_child(hat)
		"Station":
			_detail(visual, Vector3(0, 0.54, 0), Vector3(1.10, DETAIL, 1.10), "Station")
		"Pad":
			# Keep the entire trigger volume for E, leave the player visible on top.
			visual.position.y = DETAIL / 2.0
			visual.scale.y = DETAIL
			_detail(visual, Vector3(0, 0.55, 0), Vector3(0.72, 0.3, 0.72), "Steel")
		"Trigger":
			visual.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF


static func apply(zone: Node3D, mode: Dictionary) -> void:
	var sun := zone.get_node("Sun") as DirectionalLight3D
	var fill := zone.get_node("Fill") as DirectionalLight3D
	var rts: bool = mode.camera == "rts"
	var dungeon: bool = not rts and "attack" in mode.allowed_actions
	sun.light_color = Color.WHITE if rts else (Color("cedfff") if dungeon else Color("fff1dc"))
	sun.light_energy = 0.84 if dungeon else 0.94
	fill.light_color = Color("bed9ff")
	fill.light_energy = 0.42
	for body in zone.get_children():
		var visual := body.get_node_or_null("Visual") as MeshInstance3D
		if visual != null and visual.mesh.has_meta("paint") and not visual.has_meta("dressed"):
			_dress(visual)
			visual.set_meta("dressed", true)
