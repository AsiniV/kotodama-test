extends Node
## Register IR messages before the main scene calls tr() on dialogue or prompt keys.


func _ready() -> void:
	var table: Dictionary = JSON.parse_string(FileAccess.get_file_as_string("res://data/localization.json"))
	for locale in table.entries:
		var translation := Translation.new()
		translation.locale = locale
		for key in table.entries[locale]:
			translation.add_message(key, table.entries[locale][key])
		TranslationServer.add_translation(translation)
