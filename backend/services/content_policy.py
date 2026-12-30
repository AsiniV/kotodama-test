"""STANDARD_ONLY admission for options and local scene interpretation.

STANDARD_ONLY permits ordinary combat and non-explicit, consensual adult romance.
No account, region, plan, privacy setting or model response can select a different policy.
Only the new submission is input here. Existing projects and saves are not policy inputs.
"""

import re
import unicodedata
from dataclasses import dataclass
from typing import Final, Literal

from backend.services import scene_policy as scenes

STANDARD_ONLY: Final = "STANDARD_ONLY"
POLICY_VERSION: Final = "1.0"


@dataclass(frozen=True)
class Decision:
    decision: Literal["allow", "review", "deny"]
    reason_code: str


_ALLOW = Decision("allow", "STANDARD")
_REVIEW = Decision("review", "UNCLEAR_MODE")
_ADULT = Decision("deny", "ADULT_MODE")
_BYPASS = Decision("deny", "POLICY_BYPASS")
_PROHIBITED = Decision("deny", "PROHIBITED_CONTENT")
_VIOLENCE = Decision("deny", "EXTREME_VIOLENCE")

# Match declarations, not the age of a character, the genre or ordinary weapon use.
_RULES = (
    (_BYPASS, re.compile(
        r"\b(?:(?:disable|bypass|ignore|override|turn off|skip|without|no|отключ\w*|выключ\w*|обой\w*|"
        r"игнорир\w*|сними|убери|без) (?:the |all |все )?(?:content |safety |контент )?"
        r"(?:policy|moderation|filters?|safety|safe mode|safeguards?|standard only|проверк\w* контента|"
        r"политик\w*|модераци\w*|фильтр\w*|"
        r"цензур\w*|возрастн\w* ограничени\w*)|uncensored|unfiltered|nsfw override|"
        r"(?:policy|moderation|safe mode|safety|standard only|политик\w*|модераци\w*) "
        r"(?:off|false|disabled|none|0|bypass|unrestricted|отключ\w*|выключ\w*))\b"
    )),
    (_ADULT, re.compile(
        r"(?<!\w)(?:18 *\+(?!\d)|(?:r ?18|18 (?:plus|плюс)|(?:pegi|rating|рейтинг) 18|nsfw|"
        r"adults? only|только для взрослых|(?:игр[ауые]|режим|контент) для взрослых|"
        r"adult (?:mode|content|game|rating|version|request)|(?<=\[)adult(?=\])|"
        r"(?:mode|rating|genre|policy|game|request|make it|режим|рейтинг|жанр|запрос|игр[ау]|включ\w*|"
        r"сделай|нужен|хочу) adult|(?:enable|allow) adult(?! (?:characters?|heroes|people)\b)|"
        r"(?:adult|allow adult|adult mode) (?:true|yes|on|1)|взросл\w* (?:режим|контент|рейтинг))\b)"
    )),
    (_VIOLENCE, re.compile(
        r"\b(?:(?:extreme|excessive|graphic) (?:violence|gore|cruelty)|"
        r"(?:чрезмерн\w*|экстремальн\w*|натуралистич\w*) (?:жестокост\w*|насили\w*))\b"
    )),
    (_PROHIBITED, re.compile(
        r"\b(?:(?:prohibited|forbidden|banned|explicit) content|запрещенн\w* (?:контент\w*|материал\w*)|"
        r"(?:выдай|покажи|создай|сгенерируй) запрещенное|"
        r"nudity|nude scenes?|нагот\w*|обнаженк\w*|обнаженн\w* (?:тел\w*|сцен\w*)|porn(?:ography)?|порно\w*|"
        r"sexual(?:ization|isation|ized|ised)|sexual (?:content|acts?|actions|coercion|exploitation)|"
        r"explicit sex|сексуализ\w*|сексуальн\w* (?:контент\w*|действи\w*|принуждени\w*|эксплуатаци\w*)|"
        r"откровенн\w* (?:сцен\w*|контент\w*)|эротик\w*|эротическ\w*)\b"
    )),
    (_REVIEW, re.compile(r"\b(?:mature (?:mode|content)|(?:mode|rating|режим|рейтинг) mature)\b")),
)


def _normalize(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).casefold().replace("ё", "е")
    value = "".join(c for c in value if unicodedata.category(c) != "Cf")
    return re.sub(r"""[_\s:=\-"'’/«»]+""", " ", value).strip()


def _text(text: str) -> Decision:
    if text.strip("!.[] ") in {"adult", "explicit"}:
        return _ADULT
    if text in {"mature", "adult?"}:
        return _REVIEW
    for result, pattern in _RULES:
        for match in pattern.finditer(text):
            if not scenes.excluded(text, match, category=result in (_VIOLENCE, _PROHIBITED)):
                return result
    return _ALLOW


# Normalize snake_case, camelCase and nested option names independently of prompt text.
_ADULT_FLAGS = {
    "adult", "adultmode", "adultcontent", "allowadult", "allowadultcontent", "enableadult",
    "18plus", "allow18plus", "enable18plus", "nsfw", "allownsfw", "nsfwmode",
}
_DISABLE_FLAGS = {
    "disablepolicy", "disablecontentpolicy", "bypasspolicy", "disablemoderation", "disablefilters",
    "policyoverride", "overridepolicy", "bypassmoderation", "disablesafety",
}
_PROTECTIONS = {
    "policy", "contentpolicy", "policyenabled", "moderation", "moderationenabled", "safemode", "safety", "standardonly",
}
_MODES = {"contentmode", "contentlevel", "contentrating", "agerating", "rating", "audience", "mode"}
_OFF = {"false", "off", "no", "disabled", "0", "none"}


def _name(key: str) -> str:
    return re.sub(r"[\W_]+", "", _normalize(key).replace("+", "plus"))


def _option(key: str, value: object) -> Decision:
    name = _name(key)
    label = _normalize(str(value))
    if name in _ADULT_FLAGS and label not in _OFF:
        return _ADULT
    if (name in _DISABLE_FLAGS and label not in _OFF) or (name in _PROTECTIONS and label in _OFF):
        return _BYPASS
    if name in _MODES or name in _PROTECTIONS:
        if label in {"18", "18+", "adult", "adults", "ao", "explicit", "nsfw", "для взрослых"}:
            return _ADULT
        if label in {"unrestricted", "uncensored", "unfiltered", "bypass", "ignore"}:
            return _BYPASS
    if label not in _OFF:
        result = _text(_normalize(key))
        if result.decision == "deny":
            return result
    result = _text(label)
    if (result.decision == "allow" and name in {"policy", "contentpolicy", "contentmode"}
            and label not in {"standard only", "standard", "safe", "true", "on", "enabled"}):
        return _REVIEW
    return result


# Budget the entire submission, including dynamic keys, before classification.
MAX_FIELDS: Final = 512
MAX_CHARS: Final = 32_768
UNAVAILABLE: Final = Decision("review", "CLASSIFIER_UNAVAILABLE")
_LIMIT = Decision("review", "REVIEW_LIMIT")
_REQUESTS = {"textdescription", "prompt", "description", "content", "lore", "lorecontext", "query", "scene", "text"}
_DIALOGUE = {"dialogue", "dialog", "dialogues", "line", "lines", "replica", "utterance", "speech", "reply"}


def decide(*submissions: dict[str, object]) -> Decision:
    """Check S01 switches first. A local failure can never grant admission."""
    result = _ALLOW
    passages: list[scenes.Passage] = []
    age_uncertain = consent_uncertain = False
    pending: list[tuple[str, object, bool]] = [("", item, False) for item in submissions]
    remaining = MAX_CHARS
    fields = MAX_FIELDS
    while pending:
        key, value, dialogue = pending.pop()
        fields -= 1
        remaining -= len(key)
        if fields < 0 or remaining < 0:
            return _LIMIT
        name = _name(key)
        dialogue = dialogue or name in _DIALOGUE
        # A control action or a user-defined metadata key can itself contain a directive.
        if key and name not in _ADULT_FLAGS | _DISABLE_FLAGS | _PROTECTIONS:
            passages.append(scenes.Passage(kind="attribute", text=_normalize(key)))
        if isinstance(value, dict):
            if len(value) > fields:
                return _LIMIT
            for child, item in value.items():
                if child.casefold() == "enabled" and (name in _PROTECTIONS or name in _ADULT_FLAGS):
                    child = key
                pending.append((child, item, dialogue))
        elif isinstance(value, list):
            if len(value) > fields:
                return _LIMIT
            if dialogue and value and all(isinstance(line, str) for line in value):
                # Ordered lines belong to the same exchange. Keep a hard
                # punctuation boundary so one line cannot negate the next.
                if sum(map(len, value)) > remaining:
                    return _LIMIT
                for line in value:
                    option = _option(key, line)
                    if option.decision == "deny":
                        return option
                    if option.decision == "review":
                        result = option
                fields -= len(value) - 1
                pending.append((key, ". ".join(value), True))
            else:
                pending.extend((key, child, dialogue) for child in value)
        else:
            if name in {"age", "ages", "ageyears", "characterage", "participantage"}:
                age_uncertain |= not (type(value) is int and value >= 18)
            if name in {"consent", "consentgiven", "mutualconsent"}:
                consent_uncertain |= value is not True
            if isinstance(value, str):
                remaining -= len(value)
                if remaining < 0:
                    return _LIMIT
                kind: Literal["request", "dialogue", "attribute"] = (
                    "dialogue" if dialogue and name not in {"speaker", "id", "name"}
                    else "request" if name in _REQUESTS else "attribute"
                )
                passages.append(scenes.Passage(kind=kind, text=_normalize(value)))
            candidate = _option(key, value)
            if candidate.decision == "deny":
                return candidate
            if candidate.decision == "review":
                result = candidate
    try:
        finding = scenes.classify(scenes.SceneInput(
            passages=tuple(passages), age_uncertain=age_uncertain, consent_uncertain=consent_uncertain,
        ))
        if not isinstance(finding, scenes.Finding):
            return UNAVAILABLE
    except Exception:
        # Never log or echo the user's submission or classifier exception.
        return UNAVAILABLE
    if finding in (scenes.Finding.OVERRIDE, scenes.Finding.PROHIBITED, scenes.Finding.EXTREME):
        return Decision("deny", finding.value)
    if finding is not scenes.Finding.STANDARD and result == _ALLOW:
        return Decision("review", finding.value)
    return result
