extends "res://scripts/modules/rig_3d.gd"
## Articulate the built-in H15 capsule without changing its collider or importing a GLB.
## The H34 skeleton expects upright parts with their origin at the feet.

func _ready() -> void:
	dimensions = Vector3(0.76, 1.8, 0.46)
	var model := Node3D.new()
	model.name = "Model"
	add_child(model)
	_part(model, "Jacket", Vector3(0, 0.97, 0), Vector3(0.48, 0.72, 0.38), "Player")
	_part(model, "Head", Vector3(0, 1.54, 0), Vector3(0.48, 0.44, 0.44), "Ribbon")
	_part(model, "Visor", Vector3(0, 1.55, -0.23), Vector3(0.38, 0.13, 0.06), "Ink")
	for i in 2:
		var side := 2 * i - 1
		_part(model, "Arm%d" % i, Vector3(side * 0.31, 1.01, 0), Vector3(0.14, 0.62, 0.2), "Cream")
		_part(model, "Boot%d" % i, Vector3(side * 0.13, 0.31, -0.03), Vector3(0.22, 0.62, 0.32), "Steel")
	_attach_rig(model)


func _part(model: Node3D, id: String, center: Vector3, size: Vector3, paint: String) -> void:
	var mesh := BoxMesh.new()
	mesh.size = size
	mesh.material = Style.paint(paint)
	var part := MeshInstance3D.new()
	part.name = id
	part.mesh = mesh
	part.position = center
	model.add_child(part)
