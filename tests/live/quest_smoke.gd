extends SceneTree

const Quest = preload("res://quest_runtime.gd")

var events: Array = []


func _initialize() -> void:
	run.call_deferred()


func run() -> void:
	var bus := Node.new()
	bus.name = "SignalBus"
	root.add_child(bus)
	var quests := Quest.new()
	root.add_child(quests)
	bus.connect("module_quest_started", func(id): events.append(["start", id]))
	bus.connect("module_quest_completed", func(id, rewards): events.append(["complete", id, rewards]))
	bus.connect("module_quest_failed", func(id): events.append(["fail", id]))
	bus.connect("module_quest_stage_rewarded", func(id, stage, rewards): events.append([id, stage, rewards]))

	assert(not quests.start_quest("missing"))
	assert(not quests.start_quest("light_beacon"))
	assert(quests.start_quest("q_find_lantern"))  # A second JSON bundle.
	assert(quests.fail_quest("q_find_lantern"))
	assert(not quests.start_quest("q_light_beacon"))
	assert(not quests.fail_quest("q_find_lantern"))
	assert(quests.start_quest("repair_lamp"))
	assert(not quests.start_quest("repair_lamp"))
	assert(not quests.advance_quest("repair_lamp", "meet"))
	assert(quests.advance_quest("repair_lamp", "meet", {"toolkit": 1}))
	assert(not quests.advance_quest("repair_lamp", "meet", {"toolkit": 1}))

	var facts := {"location": "workshop", "fuse": 1}
	quests.quest_flags["power_off"] = true
	assert(not quests.advance_quest("repair_lamp", "repair", facts))
	facts.fuse = 2
	assert(not quests.advance_quest("repair_lamp", "repair", {"fuse": 2}))
	facts.power_off = false
	assert(not quests.advance_quest("repair_lamp", "repair", facts))
	facts.erase("power_off")
	assert(quests.advance_quest("repair_lamp", "repair", facts))
	assert(not quests.advance_quest("repair_lamp", "return"))
	assert(events == [
		["start", "q_find_lantern"], ["fail", "q_find_lantern"], ["start", "repair_lamp"],
		["repair_lamp", "repair", [{"type": "item", "id": "lens"}]],
	])

	# SaveSystem calls these hooks around its JSON file I/O.
	var saved: String = JSON.stringify(quests.serialize())
	quests.free()
	quests = Quest.new()
	root.add_child(quests)
	events.clear()
	quests.deserialize(JSON.parse_string(saved))
	assert(quests.get_stage_id("repair_lamp") == "return" and quests.quest_flags.power_off)
	assert(not quests.start_quest("q_find_lantern"))
	assert(not quests.advance_quest("repair_lamp", "repair", facts))
	assert(quests.advance_quest("repair_lamp", "return", {"lens": 1}))
	assert(not quests.advance_quest("repair_lamp", "return", {"lens": 1}))
	assert(not quests.start_quest("repair_lamp"))
	assert(not quests.fail_quest("repair_lamp"))
	assert(not quests.start_quest("light_beacon"))
	assert(quests.start_quest("fetch_oil"))
	assert(not quests.advance_quest("fetch_oil", "deliver", {"oil": 1}))
	assert(quests.advance_quest("fetch_oil", "deliver", {"oil": 1, "flask": 1}))
	quests.deserialize(JSON.parse_string(JSON.stringify(quests.serialize())))
	assert(quests.start_quest("light_beacon"))
	assert(not quests.advance_quest("light_beacon", "light"))
	assert(quests.advance_quest("light_beacon", "light", {"night": true}))
	assert(events == [
		["complete", "repair_lamp", [{"xp": 50.0}]], ["start", "fetch_oil"],
		["complete", "fetch_oil", [{"xp": 5.0}]], ["start", "light_beacon"],
		["complete", "light_beacon", [{"xp": 10.0}]],
	])

	quests.deserialize({"active_quests": ["q_find_lantern", "removed"], "completed_quests": []})
	assert(quests.get_stage_id("q_find_lantern") == "s_talk_elder")
	assert(quests.get_stage_id("removed").is_empty())
	print("quest smoke passed")
	quit()
