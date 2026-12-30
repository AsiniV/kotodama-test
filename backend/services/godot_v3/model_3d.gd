extends Node3D
## Only the room owns physics. Check the actual imported hierarchy before attaching any visual.
@export var source: PackedScene
@export var dimensions: Vector3
@export var parts: Dictionary
@export var materials: Array

const Style := preload("res://scripts/modules/style_3d.gd")
const EPS_M := 0.001


func _ready() -> void:
	var model := source.instantiate() if source != null else null
	if not _valid(model):
		if model != null:
			model.free()
		push_error("Rejected imported model at " + str(get_path()))
		return
	# Validate the imported originals first. Never edit a shared GLB mesh or its materials.
	for part: MeshInstance3D in model.get_children():
		var original := part.get_active_material(0) as StandardMaterial3D
		part.material_override = Style.model_paint(
			original.albedo_color, get_parent().get_meta("entity_id"), parts[part.name][2]
		)
	add_child(model)


func _valid(model: Node) -> bool:
	if model == null or model.get_class() != "Node3D" or not model.transform.is_equal_approx(Transform3D.IDENTITY):
		return false
	if model.get_child_count() != parts.size():
		return false
	for name in parts:
		var part := model.get_node_or_null(name) as MeshInstance3D
		if part == null or part.get_child_count() != 0 or part.mesh == null or part.mesh.get_surface_count() != 1:
			return false
		var offset: Array = parts[name][0]
		var scale_xyz: Array = parts[name][1]
		var expected := Vector3(scale_xyz[0], scale_xyz[1], scale_xyz[2])
		# Signed basis and asymmetric landmarks catch axis flips even on a square footprint.
		if not part.basis.is_equal_approx(Basis.from_scale(expected)):
			return false
		var bounds := part.transform * part.get_aabb()
		if bounds.get_center().distance_to(Vector3(offset[0], offset[1], offset[2])) > EPS_M:
			return false
		if bounds.size.distance_to(dimensions * expected) > EPS_M:
			return false
		var material := part.get_active_material(0) as StandardMaterial3D
		if material == null or material.albedo_texture != null or material.albedo_color.a != 1.0:
			return false
		var rgb: Array = materials[parts[name][2]]
		if not is_equal_approx(material.metallic, float(rgb[3])) or not is_equal_approx(material.roughness, 0.4):
			return false
		var color := material.albedo_color.srgb_to_linear()
		if Vector3(color.r, color.g, color.b).distance_to(Vector3(rgb[0], rgb[1], rgb[2])) > 0.01:
			return false
	return true
