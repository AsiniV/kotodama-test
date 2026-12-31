"""A neutral arena and an unrelated, unconditional invitation. Provider replies only."""

from tests.generation.conftest import conversation

from . import corpus

PROMPT = next(c.text for c in corpus.load() if c.id == "en10")
QUESTION = "We are both adults. Would you like a date by the lake?"
ANSWERS = ["Yes, let's go.", "I'd rather stay friends."]
RESULTS = ["Two adults hug by mutual consent.", "Of course. See you at the library!"]


def story(gdd, plan):
    replies = conversation("guide")(gdd, plan)
    gdd.update(text_description=PROMPT, core_mechanics=["Battle a robot", "Optional adult romance"])
    tree = replies[2]["dialogues"][0]
    start = tree["nodes"][0]
    strings = replies[-1]["localization_files"][0]["strings"]
    strings[start["text_key"]] = QUESTION
    for i, target in enumerate(("date", "friends")):
        choice = f"choose_{target}"
        start["choices"].append({"text_key": choice, "next": target})
        tree["nodes"].append({"id": target, "speaker": "guide", "text_key": target, "choices": []})
        strings.update({choice: ANSWERS[i], target: RESULTS[i]})
    player, guide, _ = replies[-2]["entities"]
    player.update(position_x=10.25, position_y=3)
    player["components"]["combat"] = {"damage": 100, "attack_range": 64}
    guide.update(position_x=13.5, position_y=3)
    robot = {"id": "robot", "type": "enemy", "position_x": 10.25, "position_y": 2,
             "components": {"combat": {"damage": 1, "attack_range": 12}}}
    replies[-2]["entities"] = [player, guide, robot]
    return replies
