extends MeshInstance3D
## One shared rounded outcrop inside the original static box. Collision and saves stay unchanged.
const TILE := "res://data/rock.png"
const EFFECT := "res://scripts/modules/rock.gdshader"
static var _outcrop: ArrayMesh


func _enter_tree() -> void:
	if _outcrop == null:
		var box := BoxMesh.new()
		box.subdivide_width = 7
		box.subdivide_height = 7
		box.subdivide_depth = 7
		var arrays := box.get_mesh_arrays()
		var points: PackedVector3Array = arrays[Mesh.ARRAY_VERTEX]
		var normals: PackedVector3Array = arrays[Mesh.ARRAY_NORMAL]
		var uv: PackedVector2Array = arrays[Mesh.ARRAY_TEX_UV]
		# Chip three unequal corners. Duplicate vertices on adjacent UV charts receive
		# the same positions and normals, so only the sampling changes across a seam.
		var cuts := [
			Plane(Vector3(1, 0.45, 1), 0.86).normalized(),
			Plane(Vector3(-1, 0.60, -1), 0.94).normalized(),
			Plane(Vector3(0.65, 0.80, -1), 0.93).normalized(),
		]
		for i in points.size():
			var point := points[i]
			var face := normals[i].abs()
			# Simple quality keeps one UV square per face, including its half of each bevel.
			var plane := Vector2(point.z if face.x > 0 else point.x, point.y)
			if face.y > 0:
				plane = Vector2(point.x, point.z)
			uv[i] = plane + Vector2(0.5, 0.5)
			var core := point.clamp(Vector3.ONE * -0.25, Vector3.ONE * 0.25)
			var normal := (point - core).normalized()
			point = core + 0.25 * normal
			for cut: Plane in cuts:
				var depth := cut.distance_to(point)
				if depth > 0.0:
					point -= cut.normal * depth
					normal = normal.lerp(cut.normal, smoothstep(0.0, 0.055, depth)).normalized()
			normals[i] = normal
			points[i] = point
		arrays[Mesh.ARRAY_VERTEX] = points
		arrays[Mesh.ARRAY_NORMAL] = normals
		arrays[Mesh.ARRAY_TEX_UV] = uv
		_outcrop = ArrayMesh.new()
		_outcrop.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
		_outcrop.set_meta("paint", "Static")
	mesh = _outcrop


static func _use_triplanar() -> bool:
	if not ResourceLoader.exists(EFFECT):
		return false
	if not OS.has_feature("web"):
		return DisplayServer.get_name() != "headless"
	# A slow device can restart the same ZIP in simple mode. No URL can enable an effect.
	var query := String(JavaScriptBridge.get_interface("location").search).trim_prefix("?")
	if "rock_quality=simple" in query.split("&"):
		return false
	var canvas = JavaScriptBridge.get_interface("document").getElementById("canvas")
	if canvas == null:
		return false
	var gl = canvas.getContext("webgl2")
	if gl == null or gl.isContextLost():
		return false
	var precision = gl.getShaderPrecisionFormat(gl.FRAGMENT_SHADER, gl.HIGH_FLOAT)
	return precision != null and precision.precision >= 23


static func paint(stone: Dictionary, quality: String) -> Material:
	var tile := load(TILE) as Texture2D if ResourceLoader.exists(TILE) else null
	if quality == "triplanar" and tile != null and _use_triplanar():
		var effect := load(EFFECT) as Shader
		if effect != null and not effect.get_shader_uniform_list().is_empty():
			var surface := ShaderMaterial.new()
			surface.shader = effect
			surface.set_shader_parameter("rock_map", tile)
			surface.set_shader_parameter("tiles_per_meter", stone.scale)
			surface.set_shader_parameter("roughness", stone.roughness)
			surface.set_shader_parameter("metallic", stone.metallic)
			print("Style3D: rock triplanar")
			return surface
	var simple := StandardMaterial3D.new()
	simple.albedo_texture = tile
	if tile == null:
		simple.albedo_color = Color(stone.palette[0]).lerp(Color(stone.palette[1]), 0.5)
	simple.uv1_scale = Vector3(stone.scale, stone.scale, 1.0)
	simple.roughness = stone.roughness
	simple.metallic = stone.metallic
	print("Style3D: rock simple")
	return simple
