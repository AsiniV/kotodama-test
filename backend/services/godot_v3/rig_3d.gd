extends "res://scripts/modules/model_3d.gd"
## Rigid H30 mesh parts. Pivots are fractions of the upright, feet-centered envelope.
## CharacterBody3D owns all displacement. The library only rotates local joints.
@export var clips: AnimationLibrary

# Name, parent index, pivot in model space, validated GLB parts.
const BONES := [
	["Root", -1, Vector3.ZERO, []],
	["Spine", 0, Vector3(0, 0.34, 0), ["Jacket"]],
	["Head", 1, Vector3(0, 0.74, 0), ["Head", "Visor"]],
	["ArmL", 1, Vector3(-0.405, 0.70, 0), ["Arm0"]],
	["ArmR", 1, Vector3(0.405, 0.70, 0), ["Arm1"]],
	["LegL", 0, Vector3(-0.17, 0.34, 0), ["Boot0"]],
	["LegR", 0, Vector3(0.17, 0.34, 0), ["Boot1"]],
]
const REQUIRED := {"idle": [2.0, true], "walk": [0.8, true], "attack": [0.6, false], "work": [1.2, true]}


func _ready() -> void:
	super._ready()
	var model := get_node_or_null("Model") as Node3D
	if model == null:
		return # H30 rejected the imported GLB.
	_attach_rig(model)


func _attach_rig(model: Node3D) -> void:
	var skeleton := Skeleton3D.new()
	skeleton.name = "Skeleton3D"
	model.add_child(skeleton)
	for bone in BONES:
		var index := skeleton.add_bone(bone[0])
		var parent: int = bone[1]
		var offset: Vector3 = bone[2] * dimensions
		if parent >= 0:
			skeleton.set_bone_parent(index, parent)
			offset -= BONES[parent][2] * dimensions
		skeleton.set_bone_rest(index, Transform3D(Basis.IDENTITY, offset))
	skeleton.reset_bone_poses()

	var player := AnimationPlayer.new()
	player.name = "AnimationPlayer"
	model.add_child(player)
	if clips != null:
		player.add_animation_library(&"", clips)
	var error := _rig_error(skeleton, player)
	if not error.is_empty():
		push_error("Rejected rig at %s (%s): %s" % [get_path(), source.resource_path if source else "built-in", error])
		model.free()
		return
	for i in range(1, BONES.size()):
		var attachment := BoneAttachment3D.new()
		attachment.name = BONES[i][0]
		attachment.bone_name = BONES[i][0]
		skeleton.add_child(attachment)
		for part_name in BONES[i][3]:
			var part := model.get_node(part_name) as MeshInstance3D
			part.reparent(attachment, false)
			part.position -= skeleton.get_bone_global_rest(i).origin
	player.play(&"idle")


func _rig_error(skeleton: Skeleton3D, player: AnimationPlayer) -> String:
	if find_children("*", "Skeleton3D", true, false).size() != 1 or skeleton.get_bone_count() != BONES.size():
		return "Expected a single seven-bone skeleton"
	if player.get_node(player.root_node).get_node_or_null("Skeleton3D") != skeleton:
		return "Unresolved skeleton track target"
	for i in BONES.size():
		if skeleton.get_bone_name(i) != BONES[i][0] or skeleton.get_bone_parent(i) != BONES[i][1]:
			return "Wrong bone or parent: " + BONES[i][0]
		var rest := Transform3D(Basis.IDENTITY, BONES[i][2] * dimensions)
		if not skeleton.get_bone_global_rest(i).is_equal_approx(rest):
			return "Wrong pivot: " + BONES[i][0]
	for clip: String in REQUIRED:
		if not player.has_animation(clip):
			return "Missing required clip " + clip
		var anim := player.get_animation(clip)
		var loop := Animation.LOOP_LINEAR if REQUIRED[clip][1] else Animation.LOOP_NONE
		if not is_equal_approx(anim.length, REQUIRED[clip][0]) or anim.loop_mode != loop:
			return "Wrong length or loop for " + clip
		if anim.get_track_count() != BONES.size() - 1:
			return "Wrong track count for " + clip
		var moving := false
		for i in anim.get_track_count():
			var joint := skeleton.get_bone_name(i + 1)
			var path := NodePath("Skeleton3D:" + joint)
			if anim.track_get_path(i) != path or anim.track_get_type(i) != Animation.TYPE_ROTATION_3D \
					or not anim.track_is_enabled(i) or anim.track_get_key_count(i) != 5:
				return "Invalid track %s/%s" % [clip, joint]
			for key in 5:
				var q: Quaternion = anim.track_get_key_value(i, key)
				if not q.is_finite() or not q.is_normalized() \
						or not is_equal_approx(anim.track_get_key_time(i, key), anim.length * key / 4.0) \
						or (key in [0, 4] and not q.is_equal_approx(Quaternion.IDENTITY)):
					return "Invalid key %s/%s/%d" % [clip, joint, key]
				moving = moving or not q.is_equal_approx(Quaternion.IDENTITY)
		if not moving:
			return "Static clip " + clip
	if player.get_animation_list().size() != REQUIRED.size():
		return "Unexpected clip"
	return ""
