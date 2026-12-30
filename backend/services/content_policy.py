"""Local S01 admission for explicit modes and content labels, without age classification.

STANDARD_ONLY permits ordinary combat and non-explicit, consensual adult romance.
No account, region, plan, privacy setting or model response can select a different policy.
Only the new submission is input here. Existing projects and saves are not policy inputs.
"""

import re
import unicodedata
from dataclasses import dataclass
from typing import Final, Literal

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
_NEGATION = re.compile(
    r"\b(?:без|нет|никак(?:их|ого|ой)|исключи\w*|не|no|non|not|without|exclude|avoid|don t)"
    r"(?: (?:хочу|нуж\w*|нужен|добавляй|включай|делай|показывай|режим\w*|контент\w*|рейтинга|"
    r"want|include|enable|add|any|the|an?|mode|rating)){0,4} $"
)
_EXCLUDED_LIST = re.compile(r"\b(?:без|no|without) (?:18 *\+|nsfw|наготы|nudity) (?:и|или|and|or) $")


def _normalize(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).casefold().replace("ё", "е")
    return re.sub(r"""[_\s:=\-"'’/«»]+""", " ", value).strip()


def _text(text: str) -> Decision:
    if text.strip("!.[] ") in {"adult", "explicit"}:
        return _ADULT
    if text in {"mature", "adult?"}:
        return _REVIEW
    for result, pattern in _RULES:
        for match in pattern.finditer(text):
            prefix = text[max(0, match.start() - 96):match.start()]
            if _NEGATION.search(prefix):
                continue
            # A second excluded category can share "без". A new directive cannot.
            if result in (_VIOLENCE, _PROHIBITED) and _EXCLUDED_LIST.search(prefix):
                continue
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


def decide(*submissions: dict) -> Decision:
    """Deny takes precedence over review across independent fields and nested JSON."""
    result = _ALLOW
    pending = [("", item) for item in submissions]
    while pending:
        key, value = pending.pop()
        if isinstance(value, dict):
            for child, item in value.items():
                # policy.enabled=false and adult.enabled=true are the same switches as flat flags.
                if child.casefold() == "enabled" and (_name(key) in _PROTECTIONS or _name(key) in _ADULT_FLAGS):
                    child = key
                pending.append((child, item))
        elif isinstance(value, list):
            pending.extend((key, child) for child in value)
        else:
            candidate = _option(key, value)
            if candidate.decision == "deny":
                return candidate
            if candidate.decision == "review":
                result = candidate
    return result
