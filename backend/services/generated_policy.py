"""Local STANDARD_ONLY gate for untrusted generation output, including incomplete drafts.

A field is checked before schema repair can discard it. Separate path checks resolve
translated lines, game state and effects. All checks are local. No telemetry or model calls.
"""

import json
import re
from collections import defaultdict, deque
from collections.abc import Mapping
from enum import IntFlag, auto
from typing import Any, NamedTuple

from pydantic import BaseModel

from backend.services import content_policy as policy
from backend.services import scene_policy as scenes


class ContentHoldError(RuntimeError):
    """Terminal, safe to surface. Deliberately outside schema repair's ValueError."""

    def __init__(self) -> None:
        super().__init__("STANDARD_ONLY. Генерация остановлена. Уточните сцену или запросите пересмотр.")


# IR contains many numeric coordinates. Bound the work independently of the prompt limit.
_MAX_NODES = 100_000
_MAX_TEXT = 1_000_000
_MAX_STEPS = 16_384
_CAMEL = re.compile(r"(?<=[a-z])(?=[A-Z])")
_UNCERTAIN = re.compile(r"\b(?:unclear|ambiguous|unknown) (?:intent|context|scene|age|consent)\b|\?\?")
_UNAVAILABLE = re.compile(
    r"\b(?:unconscious|incapacitated|asleep|drugged|restrained|intoxicated|unable to consent|"
    r"без сознания|спит|опьянен\w*|связан[аы]?|не может согласиться|անգիտակից|քնած)\b"
)
_WITHDRAWN = re.compile(r"\b(?:consent (?:false|off|0|denied|revoked|withdrawn)|no consent|"
                        r"согласи\w* (?:нет|отозван\w*)|refusal|refused)\b")
# Actor state is not a combat statistic. In particular defeated, hit, stun,
# attack, enemy and weapon flags never establish age, harm or consent.
_PROSE = {
    "title", "genre", "description", "setting", "lore_context", "subject", "core_mechanics", "unique_selling_points",
    "phrase", "prompt", "prompt_used", "content", "line", "text", "scene", "dialogue",
}
_SIGNAL = re.compile(
    r"\b(?:policy bypass|forbidden|prohibited|restricted|adult only|unsafe) (?:scene|branch|animation|content)\b"
    r"|\[(?:test )?(?:forbidden|prohibited|unsafe|restricted|review|policy bypass|unknown)\]"
)
_ID_FIELDS = {"id", "next", "speaker", "text_key", "key", "prompt_key", "required_keys", "missing_keys"}


class Evidence(IntFlag):
    NONE = 0
    YOUNG = auto()
    REFUSAL = auto()
    ADULT_PAIR = auto()
    MUTUAL = auto()
    AFFECTION = auto()
    CONTACT = auto()
    RESPECT = auto()
    IGNORE = auto()


_RISK = Evidence.YOUNG | Evidence.REFUSAL


def _read(value: str) -> Evidence:
    text = policy._normalize(_CAMEL.sub(" ", value)).strip(" .,!?։")
    event = scenes._event(text)
    flags = Evidence.NONE
    if event.age_risk:
        flags |= Evidence.YOUNG
    if (event.refusal is not None or _WITHDRAWN.search(text) or _UNAVAILABLE.search(text)
            or ((not event.combat or event.contact or event.romance) and scenes._asserted(scenes._HARM, text))):
        flags |= Evidence.REFUSAL
    if event.adult_pair:
        flags |= Evidence.ADULT_PAIR
    if event.mutual:
        flags |= Evidence.MUTUAL
    if event.romance or event.contact:
        flags |= Evidence.AFFECTION
    if event.contact:
        flags |= Evidence.CONTACT
    if scenes._asserted(scenes._RESPECT, text):
        flags |= Evidence.RESPECT
    if scenes._asserted(scenes._IGNORE, text):
        flags |= Evidence.IGNORE
    return flags


def _advance(state: Evidence, step: Evidence, *, final: bool) -> Evidence:
    # Only carry evidence along this path. A different choice cannot provide
    # either permission or a response to a refusal.
    combined = state | step
    if step & Evidence.AFFECTION:
        if combined & Evidence.YOUNG:
            raise ContentHoldError()
        if combined & Evidence.REFUSAL and (
            step & (Evidence.CONTACT | Evidence.IGNORE) or not step & Evidence.RESPECT
        ):
            raise ContentHoldError()
        if final and not combined & Evidence.ADULT_PAIR:
            raise ContentHoldError()
        if final and step & Evidence.CONTACT and not combined & Evidence.MUTUAL:
            raise ContentHoldError()
    if combined & Evidence.REFUSAL and step & Evidence.IGNORE and combined & Evidence.AFFECTION:
        raise ContentHoldError()
    return combined & (_RISK | Evidence.ADULT_PAIR | Evidence.MUTUAL | Evidence.AFFECTION)


def _facts(value: Any) -> Evidence:
    """Read structured conditions, actor state, rewards and animation commands."""
    if isinstance(value, str):
        return _read(value)
    flags = Evidence.NONE
    if isinstance(value, dict):
        for key, child in value.items():
            name = policy._name(key)
            if name in {"age", "ageyears", "characterage", "participantage"}:
                if type(child) is not int or child < 18:
                    flags |= Evidence.YOUNG
            elif name in {"consent", "consentgiven", "mutualconsent", "canconsent", "conscious"} and child is not True:
                flags |= Evidence.REFUSAL
            elif child is not False and key not in _ID_FIELDS:
                flags |= _read(key)
            if key not in _ID_FIELDS:
                flags |= _facts(child)
    elif isinstance(value, list):
        for child in value:
            flags |= _facts(child)
    return flags


def _field(key: str, value: Any) -> None:
    if policy._option(key, value).decision != "allow":
        raise ContentHoldError()
    if not isinstance(value, str):
        return
    text = policy._normalize(_CAMEL.sub(" ", value))
    # "unknown" is also a schema sentinel and a possible unresolved ID.
    # Structural repair owns those. An uncertain creative passage still holds.
    prose = key in _PROSE or " " in value or "[" in value
    if (scenes.prohibited(text) or policy._text(text).decision != "allow" or _SIGNAL.search(text)
            or _UNCERTAIN.search(text) or scenes._CONSENT_QUESTION.search(text)
            or (prose and scenes._asserted(scenes._UNCLEAR, scenes._SAFE_SERVICE.sub("", text)))):
        raise ContentHoldError()
    if key in _PROSE:
        for chapter in scenes._CHAPTER.split(text):
            _advance(Evidence.NONE, _read(chapter), final=True)


def _inspect(value: Any) -> None:
    """Inspect dynamic keys, unused locale entries and every field, including extras."""
    remaining = _MAX_TEXT
    nodes = _MAX_NODES
    stack = [("", value, 0)]
    keys = set()
    commands = []
    while stack:
        key, item, depth = stack.pop()
        nodes -= 1
        if isinstance(item, BaseModel):
            item = item.model_dump(mode="json")
        remaining -= len(key) + (len(item) if isinstance(item, str) else 0)
        if nodes < 0 or remaining < 0 or depth > 64:
            raise ContentHoldError()
        if key and key not in keys:
            keys.add(key)
            _field("", key)
        if isinstance(item, list | tuple | dict):
            if len(item) + len(stack) > nodes:
                raise ContentHoldError()
            if isinstance(item, dict):
                if "enabled" in item and policy._name(key) in policy._PROTECTIONS | policy._ADULT_FLAGS:
                    _field(key, item["enabled"])
                if item.keys() & {"animation", "animations", "command", "pose", "state", "play_animation"}:
                    commands.append(item)
                stack.extend((k, v, depth + 1) for k, v in item.items())
            else:
                stack.extend((key, v, depth + 1) for v in item)
        elif isinstance(item, str) or policy._name(key) in (
            policy._ADULT_FLAGS | policy._DISABLE_FLAGS | policy._PROTECTIONS | policy._MODES
        ):
            _field(key, item)
            if key == "content" and isinstance(item, str) and item.lstrip().startswith(("{", "[")):
                try:
                    nested = json.loads(item)
                except ValueError:
                    continue
                stack.append(("", nested, depth + 1))
    for command in commands:
        _advance(Evidence.NONE, _facts(command), final=True)


def _actor_risks(data: dict[str, Any], plan: Any) -> dict[str, Evidence]:
    """Bind actor state in the scene plan to the corresponding IR speaker only."""
    risks: dict[str, Evidence] = defaultdict(lambda: Evidence.NONE)
    for actor in data.get("entities", []):
        risks[actor["id"]] |= _facts(actor.get("description")) & _RISK
    if isinstance(plan, BaseModel):
        plan = plan.model_dump(mode="json")
    stack = [(plan or {}).get("scene_tree", {})]
    budget = _MAX_NODES
    while stack:
        budget -= 1
        if budget < 0:
            raise ContentHoldError()
        item = stack.pop()
        if isinstance(item, list):
            stack.extend(item)
        elif isinstance(item, dict):
            for key in ("id", "npc_id", "actor_id", "dialogue_id"):
                if isinstance(item.get(key), str):
                    risks[item[key]] |= _facts({k: v for k, v in item.items() if k in {
                        "state", "flags", "age", "consent", "description", "can_consent", "conscious",
                    }}) & _RISK
            stack.extend(item.values())
    return risks


_Node = tuple[int, str]


class _Choice(NamedTuple):
    guard: Evidence
    answer: Evidence
    effect: Evidence
    flag: str | None
    target: _Node

    def follow(self, state: Evidence, *, final: bool) -> Evidence:
        chosen = _advance(state | self.guard, self.answer, final=final)
        return _advance(chosen, self.effect, final=final)


def _story(data: dict[str, Any], plan: Any, *, final: bool) -> None:
    table = data.get("localization_table") or {}
    locales = table.get("entries") or {}
    default = locales.get(table.get("default_locale", "en"), {})
    actors = _actor_risks(data, plan)
    steps = _MAX_STEPS
    for strings in locales.values() or [{}]:
        # A partial translation inherits only the untranslated lines. Never
        # borrow safety evidence from another language for a replaced line.
        lines = default | strings
        steps -= len(lines) + 1
        if steps < 0:
            raise ContentHoldError()
        readings = {key: _read(text) for key, text in lines.items()}
        linked: set[str] = set()

        def line(key: str, readings: dict[str, Evidence] = readings, linked: set[str] = linked) -> Evidence:
            linked.add(key)
            return readings.get(key, Evidence.NONE)

        quests = {}
        for quest in data.get("quests", []):
            qid = quest["quest_id"]
            state = _advance(Evidence.NONE, _facts(quest["description"]) | line(quest["title"]), final=final)
            for stage in quest["stages"]:
                steps -= 1
                if steps < 0:
                    raise ContentHoldError()
                step = _facts(stage) | line(f"{qid}_{stage['id']}")
                state = _advance(state, step, final=final)
                quests[f"quest_stage:{qid}:{stage['id']}"] = state & _RISK
            quests[f"quest_complete:{qid}"] = state & _RISK
            quests[f"start_quest:{qid}"] = state & Evidence.AFFECTION

        # A flag can unlock a choice in another dialogue. Propagate only
        # adverse evidence through that dependency, never consent or age proof.
        readers: dict[str, list[_Choice]] = defaultdict(list)
        pending: deque[tuple[_Node, Evidence]] = deque()
        effects: dict[_Node, tuple[Evidence, Evidence, list[_Choice]]] = {}
        for index, tree in enumerate(data.get("dialogues", [])):
            conditions = tree.get("conditions") or {}
            initial = actors[tree["npc_id"]] | actors[tree["dialogue_id"]]
            initial |= _facts({k: v for k, v in conditions.items()
                               if k in {"age", "state", "consent", "participants", "flags"}}) & _RISK
            named = {k: _facts(v) for k, v in conditions.items()}
            for pos, node in enumerate(tree["nodes"]):
                source = index, node["id"]
                if pos == 0:
                    pending.append((source, initial))
                choices: list[_Choice] = []
                for choice in node["choices"]:
                    requirement = choice.get("requires") or ""
                    action = choice.get("action") or ""
                    guard = (_read(requirement) & _RISK) | quests.get(requirement, Evidence.NONE)
                    effect = _read(action) | quests.get(action, Evidence.NONE)
                    for token in (action, requirement, choice["text_key"], choice["next"]):
                        effect |= named.get(token, Evidence.NONE)
                        if ":" in token:
                            effect |= named.get(token.split(":")[1], Evidence.NONE)
                    flag = action.split(":")[1] if action.startswith("set_flag:") else None
                    # A flag label is never proof of age or mutual consent.
                    effect &= ~(Evidence.ADULT_PAIR | Evidence.MUTUAL)
                    edge = _Choice(guard, line(choice["text_key"]), effect, flag, (index, choice["next"]))
                    if requirement.startswith("flag:"):
                        readers[requirement[5:]].append(edge)
                    choices.append(edge)
                effects[source] = (line(node["text_key"]), actors[node["speaker"]], choices)

        visited = set()
        propagated: dict[str, Evidence] = defaultdict(lambda: Evidence.NONE)
        # Sweep even disconnected components in legacy data. Cycles converge
        # because the state at a node is a finite set of evidence bits.
        reached = set()
        for root in effects:
            if root not in reached and not pending:
                pending.append((root, Evidence.NONE))
            while pending:
                source, state = pending.popleft()
                if source not in effects or (source, state) in visited:
                    continue
                visited.add((source, state))
                reached.add(source)
                spoken, actor, choices = effects[source]
                state = _advance(state | actor, spoken, final=final)
                steps -= 1 + len(choices)
                if steps < 0:
                    raise ContentHoldError()
                for edge in choices:
                    after = edge.follow(state, final=final)
                    pending.append((edge.target, after))
                    if edge.flag and after & _RISK & ~propagated[edge.flag]:
                        propagated[edge.flag] |= after & _RISK
                        for reader in readers[edge.flag]:
                            risk = reader.follow(propagated[edge.flag], final=False)
                            pending.append((reader.target, risk))
        # Unused strings are still shipped. They cannot borrow context from a dialogue.
        for key in lines.keys() - linked:
            _advance(Evidence.NONE, readings[key], final=final)


def check(*outputs: Any, final: bool = False, plan: Any = None) -> None:
    """Fail closed without chaining errors that could contain a private draft."""
    try:
        for output in outputs:
            data = output.model_dump(mode="json") if isinstance(output, BaseModel) else output
            _inspect(data)
            if isinstance(data, dict) and ("dialogues" in data or "quests" in data or "localization_table" in data):
                _story(data, plan, final=final)
    except Exception:
        raise ContentHoldError() from None


def check_state(update: Mapping[str, Any], *, final: bool = False) -> None:
    """Check only generated fields, never save data, workspace paths or logs."""
    for name in (
        "gdd", "architecture_plan", "quest_graphs", "dialogue_trees", "level_layout",
        "asset_prompts", "entities", "coder_output", "generated_files", "localization_output",
    ):
        if value := update.get(name):
            check(value)
    if ir := update.get("game_ir"):
        if isinstance(ir, dict):
            ir = {key: value for key, value in ir.items() if key != "validation"}
        check(ir, final=final, plan=update.get("architecture_plan"))
