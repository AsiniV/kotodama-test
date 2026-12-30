extends RefCounted
## Only the trusted builder can install this module, the shader and the optional tile.
const EFFECT := "res://scripts/modules/natural.gdshader"
const TILE := "res://data/grain.png"
const KINDS := ["wood", "metal", "stone"]
const ROLES := {"Station": "wood", "Oak": "wood", "Steel": "metal", "Static": "stone"}
var paints := {}
var props := {}
var models := {}


func _init(profile: Dictionary) -> void:
	if not ResourceLoader.exists(EFFECT):
		return
	var shader := load(EFFECT) as Shader
	if shader == null or shader.get_shader_uniform_list().is_empty():
		return
	var tile: Texture2D
	if profile.bake and ResourceLoader.exists(TILE):
		tile = load(TILE) as Texture2D
	props = profile.props
	models = profile.models
	for entity: String in props:
		if props[entity] is Dictionary:
			var quality: String = props[entity].quality
			if not paints.has(quality):
				paints[quality] = load("res://scripts/modules/rock_3d.gd").paint(profile.stone, quality)
			props[entity] = quality
	for kind: String in KINDS:
		var spec: Dictionary = profile[kind]
		var surface := ShaderMaterial.new()
		surface.shader = shader
		surface.set_shader_parameter("pattern", KINDS.find(kind))
		surface.set_shader_parameter("low_color", Color(spec.palette[0]))
		surface.set_shader_parameter("high_color", Color(spec.palette[1]))
		surface.set_shader_parameter("surface_roughness", spec.roughness)
		surface.set_shader_parameter("surface_metallic", spec.metallic)
		surface.set_shader_parameter("amount", spec.noise)
		surface.set_shader_parameter("frequency", spec.scale)
		surface.set_shader_parameter("offset", Vector2(int(profile.seed) % 256, int(profile.seed) / 256))
		surface.set_shader_parameter("baked", tile != null)
		if tile != null:
			surface.set_shader_parameter("grain_map", tile)
		paints[kind] = surface
	print("Style3D: natural ", "baked" if tile != null else "procedural")


func prop(key: String, entity: String) -> Material:
	return paints.get(props.get(entity, ROLES.get(key, "")))


func model(entity: String, index: int) -> Material:
	if models.has(entity):
		return paints.get(models[entity][index])
	return null
