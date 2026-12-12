extends SceneTree
## Only send input and observe the configured main scene, its signals and rendered pixels.

var hero: CharacterBody2D
var sprite: AnimatedSprite2D
var camera: Camera2D
var tick := 0
var finished := 0
var attacks: Array[Node] = []
var last := ""
var seen := {}


func _initialize() -> void:
	_run.call_deferred()


func _click() -> void:
	for pressed in [true, false]:
		var click := InputEventMouseButton.new()
		click.button_index = MOUSE_BUTTON_LEFT
		click.pressed = pressed
		root.push_input(click)


func _observe(count: int) -> void:
	for i in count:
		await RenderingServer.frame_post_draw
		tick += 1
		var key := "%s-%d" % [sprite.animation, sprite.frame]
		if key == last:
			continue
		last = key
		var center := (root.get_final_transform() * sprite.get_global_transform_with_canvas()).origin
		print("tick=%03d clip=%s frame=%d body_x=%.2f camera_x=%.2f screen=%s" % [
			tick, sprite.animation, sprite.frame, hero.global_position.x,
			camera.get_screen_center_position().x, center])
		if not seen.has(key):
			var viewport := root.get_texture().get_image()
			var crop := viewport.get_region(Rect2(Vector2i(center) - Vector2i(24, 24), Vector2i(48, 48)))
			var status := crop.save_png("res://%s.png" % key)
			assert(status == OK)
			seen[key] = true


func _run() -> void:
	var main: String = ProjectSettings.get_setting("application/run/main_scene")
	var status := change_scene_to_file(main)
	assert(status == OK)
	while current_scene == null:
		await process_frame
	hero = current_scene.get_node("World/Player")
	sprite = hero.get_node("Sprite")
	camera = hero.get_node("Camera2D")
	var guard := current_scene.get_node("World/guard")
	assert(hero.get_node("Collider").shape != null and camera.is_current())
	assert(sprite.is_visible_in_tree() and sprite.is_playing())
	root.get_node("SignalBus").connect(&"module_attacked", func(actor): attacks.append(actor))
	sprite.animation_finished.connect(func(): finished += 1)
	await _observe(2)
	_click() # Out of range.
	await _observe(61)
	assert(hero.position == Vector2(100, 100) and attacks.is_empty())
	var start := camera.get_screen_center_position()
	Input.action_press("move_right")
	await _observe(60)
	assert(hero.position.x >= 218 and camera.get_screen_center_position().x - start.x > 100)
	assert(attacks == [guard] and sprite.animation == &"walk")

	_click()
	await _observe(30)
	var blocked := hero.position
	assert(attacks == [guard, hero] and guard.health == 99 and finished == 1)
	assert(sprite.animation == &"idle" and Input.is_action_pressed("move_right"))
	_click() # Cooldown still active.
	await _observe(35)
	assert(hero.get_slide_collision_count() > 0 and hero.position.distance_to(blocked) <= hero.safe_margin)
	assert(sprite.animation == &"idle" and guard.health == 99 and attacks.count(hero) == 1)
	print("blocked with right held, attack returned to idle, cooldown respected")

	Input.action_release("move_right")
	_click()
	await _observe(6)
	Input.action_press("move_left")
	await _observe(24)
	assert(hero.position.x < blocked.x and guard.health == 98 and attacks.count(hero) == 2)
	assert(finished == 2 and sprite.animation == &"walk")
	Input.action_release("move_left")
	await _observe(3)
	assert(sprite.animation == &"idle")
	print("second attack returned to walk, release returned to idle")
	unload_current_scene()
	await process_frame
	quit()
