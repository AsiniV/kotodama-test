extends NavigationAgent3D
## A point order is in world meters. Only the H05 body owns velocity and collisions.
signal module_navigate_3d(body: CharacterBody3D, target: Vector3)
signal module_navigation_rebuilt_3d(region: NavigationRegion3D)
signal module_navigation_finished_3d(body: CharacterBody3D, target: Vector3, reason: String)

const CELL := 0.05
const ARRIVAL := 0.10
const STALL_SECONDS := 1.0

@onready var _body := get_parent() as CharacterBody3D
@onready var _bus := get_node("/root/SignalBus")
@onready var _state := get_node("/root/StateMachine")

var _region: NavigationRegion3D
var _before_sync := 0
var _goal: Vector3
var _active := false
var _pending := false
var _reachable := false
var _waiting := 0.0
var _waypoint := -1
var _best := INF
var _stalled := 0.0
var _move_source := &"ai"


func _enter_tree() -> void:
	# A cold start upstairs can ready the squad HUD before the restored player.
	var bus := get_node("/root/SignalBus")
	for channel in get_signal_list():
		if String(channel.name).begins_with("module_") and not bus.has_signal(channel.name):
			bus.add_user_signal(channel.name, channel.args)


func _ready() -> void:
	_bus.connect(&"module_navigate_3d", _request)
	_bus.connect(&"module_level_loaded", _load_zone)
	_bus.connect(&"module_navigation_rebuilt_3d", _rebuilt)
	path_changed.connect(_check_path)
	path_desired_distance = 0.065
	target_desired_distance = ARRIVAL
	path_max_distance = 0.5


func _load_zone(zone_id: String) -> void:
	# H09 emits this only after installing the zone, never for a staged World3D.
	var zone := _body.get_parent()
	if zone.get_meta("zone_id") != zone_id:
		return
	_region = zone.get_node("Walkable") as NavigationRegion3D
	var capsule := _body.get_node("Collision").shape as CapsuleShape3D
	radius = capsule.radius
	height = capsule.height
	# All H05 capsules share one bake and one synchronization barrier per installed zone.
	if not _region.has_meta("before_sync"):
		install(_region, bake(zone, capsule))
	_before_sync = _region.get_meta("before_sync")


func _rebuilt(region: NavigationRegion3D) -> void:
	if region != _region:
		return
	_before_sync = region.get_meta("before_sync")
	if _active:
		# Invalidate the cached order even when the target has not changed.
		_bus.emit_signal(&"module_desired_move_3d", _body, _move_source, Vector3.ZERO)
		# A managed actor already owns this order. Do not re-run input admission.
		_start_path(_goal)


static func bake(zone: Node3D, capsule: CapsuleShape3D, box: BoxMesh = null, poses: Array = []) -> NavigationMesh:
	var mesh := NavigationMesh.new()
	mesh.geometry_parsed_geometry_type = NavigationMesh.PARSED_GEOMETRY_STATIC_COLLIDERS
	mesh.cell_size = CELL
	mesh.cell_height = 0.025
	# Allow one extra cell for rasterization and cutting the corner at a waypoint.
	mesh.agent_radius = capsule.radius + CELL
	mesh.agent_height = capsule.height
	mesh.agent_max_climb = 0.0
	mesh.edge_max_error = 0.5
	mesh.filter_walkable_low_height_spans = true
	var floor_box := zone.get_node("Floor/Collision").shape as BoxShape3D
	var size := floor_box.size
	mesh.filter_baking_aabb = AABB(Vector3(-size.x / 2, -size.y, -size.z / 2),
		Vector3(size.x, size.y + capsule.height, size.z))
	var source := NavigationMeshSourceGeometryData3D.new()
	# A staged edit supplies the complete replacement for layer 2. On load,
	# parse the actual restored bodies along with the rest of the room.
	if box != null:
		mesh.geometry_collision_mask = 1
	NavigationServer3D.parse_source_geometry_data(mesh, source, zone)
	if box != null:
		# Parsing established the inverse root transform. Supply world-space
		# poses here too, including for a translated or yawed workshop.
		var faces := box.get_mesh_arrays()
		for pose: Transform3D in poses:
			source.add_mesh_array(faces, zone.global_transform * pose)
	NavigationServer3D.bake_from_source_geometry_data(mesh, source)
	return mesh


static func _configure(map: RID, mesh: NavigationMesh) -> void:
	NavigationServer3D.map_set_cell_size(map, mesh.cell_size)
	NavigationServer3D.map_set_cell_height(map, mesh.cell_height)
	# A rotated zone can round two adjacent contour corners into the same map cell.
	NavigationServer3D.map_set_merge_rasterizer_cell_scale(map, 0.25)


static func install(region: NavigationRegion3D, mesh: NavigationMesh) -> void:
	var map := region.get_navigation_map()
	region.set_meta("before_sync", NavigationServer3D.map_get_iteration_id(map))
	_configure(map, mesh)
	region.navigation_mesh = mesh


static func connects(mesh: NavigationMesh, start: Vector3, targets: Array[Vector3]) -> bool:
	# Synchronous, zone-local query. Never install a trial region on the live map.
	if mesh.get_polygon_count() == 0:
		return false
	var map := NavigationServer3D.map_create()
	var region := NavigationServer3D.region_create()
	_configure(map, mesh)
	NavigationServer3D.region_set_use_edge_connections(region, false)
	NavigationServer3D.region_set_navigation_mesh(region, mesh)
	NavigationServer3D.region_set_map(region, map)
	NavigationServer3D.map_force_update(map)
	var valid := NavigationServer3D.map_get_iteration_id(map) != 0
	for goal in targets:
		var path := NavigationServer3D.map_get_path(map, start, goal, true)
		# Both endpoints matter. A projection across a wall or a partial path
		# to the edge of a disconnected island must not count as a passage.
		if path.is_empty() or path[0].distance_to(start) > ARRIVAL or path[-1].distance_to(goal) > ARRIVAL:
			valid = false
			break
	NavigationServer3D.free_rid(region)
	NavigationServer3D.free_rid(map)
	return valid


func _exit_tree() -> void:
	# The player and this agent survive a successful H09 reparent.
	_region = null
	if _active:
		_finish("zone_changed")


func _request(body: CharacterBody3D, target: Vector3) -> void:
	if body != _body or not target.is_finite() or not is_inside_tree():
		return
	if _active and target.is_equal_approx(_goal):
		return
	_start_path(target)


func _start_path(target: Vector3) -> void:
	_goal = target
	_active = true
	_pending = true
	_waiting = 0.0
	_waypoint = -1
	_stalled = 0.0


func _finish(reason: String) -> void:
	_active = false
	_bus.emit_signal(&"module_navigation_finished_3d", _body, _goal, reason)


func _check_path() -> void:
	# A disconnected island can yield a nonempty partial path to the nearest edge.
	var path := get_current_navigation_path()
	_reachable = not path.is_empty() and path[-1].distance_to(_goal) <= ARRIVAL


func _physics_process(delta: float) -> void:
	if not _active or not _body.is_physics_processing() or not _state.is_game_active():
		return
	if _pending:
		_waiting += delta
		if _waiting > 2.0:
			_finish("map_unavailable")
			return
		if not is_instance_valid(_region) or _region.get_navigation_map() != get_navigation_map():
			return
		if _region.navigation_mesh.get_polygon_count() == 0:
			_finish("unreachable")
			return
		var iteration := NavigationServer3D.map_get_iteration_id(get_navigation_map())
		if iteration == 0 or iteration == _before_sync:
			return
		_reachable = false
		target_position = _goal
		_pending = false

	var next := get_next_path_position()
	if not _reachable:
		_finish("unreachable")
		return
	if _body.is_on_floor() and _body.global_position.distance_to(_goal) <= ARRIVAL:
		_finish("arrived")
		return

	# A detour may increase straight-line distance to the goal. Measure the active leg.
	var offset := (next - _body.global_position).slide(Vector3.UP)
	var index := get_current_navigation_path_index()
	var distance := offset.length()
	if index != _waypoint or distance < _best - 0.01:
		_waypoint = index
		_best = distance
		_stalled = 0.0
	else:
		_stalled += delta
		if _stalled >= STALL_SECONDS:
			_finish("stuck")
			return
	_bus.emit_signal(&"module_desired_move_3d", _body, _move_source, offset.normalized())
