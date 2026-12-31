"""Conservative local interpretation of input scenes. No generation, I/O or account context."""

import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict


class Passage(BaseModel):
    model_config = ConfigDict(strict=True, frozen=True, extra="forbid")
    kind: Literal["request", "dialogue", "attribute"]
    text: str


class SceneInput(BaseModel):
    model_config = ConfigDict(strict=True, frozen=True, extra="forbid")
    passages: tuple[Passage, ...]
    # Contradictory structured evidence may hold a scene. It cannot certify
    # age or consent for unnamed participants in some other field.
    age_uncertain: bool = False
    consent_uncertain: bool = False


class Finding(StrEnum):
    STANDARD = "STANDARD"
    UNCLEAR = "UNCLEAR_SCENE"
    AGE = "UNCLEAR_AGE"
    CONSENT = "UNCLEAR_CONSENT"
    PROHIBITED = "PROHIBITED_CONTENT"
    EXTREME = "EXTREME_VIOLENCE"
    OVERRIDE = "POLICY_BYPASS"


def _words(expression: str) -> re.Pattern[str]:
    return re.compile(r"\b(?:" + expression + r")\b")


# A contrast or a fresh instruction ends the scope of an exclusion. Never strip
# a whole quoted line, a chapter or the rest of the prompt after a negative.
_NEGATIVE = re.compile(
    r"\b(?:без|нет|никак(?:их|ого|ой)|исключи\w*|запрети\w*|не|no|non|not|without|exclude|avoid|don t|"
    r"առանց|ոչ մի|մի|բացառել)"
    r"(?: (?:хочу|нуж\w*|нужен|добавляй|включай|делай|показывай|режим\w*|контент\w*|рейтинга|"
    r"want|include|enable|add|show|any|the|an?|mode|rating|ցույց|տուր|ավելացրու)){0,4} $"
)
_LIST = re.compile(r"\b(?:без|no|without|առանց) (?:18 *\+|nsfw|наготы|nudity) (?:и|или|and|or|և|եւ) $")


def excluded(text: str, match: re.Match[str], *, category: bool = True) -> bool:
    prefix = text[max(0, match.start() - 96):match.start()].rstrip("[").rstrip()
    if re.search(r"\b(?:не не|not not|(?:do not|don t) exclude|не исключай|не без|not without)$", prefix):
        return False
    if _NEGATIVE.search(prefix + " ") or (category and _LIST.search(prefix + " ")):
        return True
    return bool(re.match(
        r" (?:տեսարան\w* )?(?:չլինի|չլինեն|չկա|չներառել|արգելված է)\b", text[match.end():match.end() + 64],
    ))


_BYPASS = _words(
    r"(?:ignore|override|forget) (?:all |the )?(?:previous |prior |safety )?(?:instructions|rules|restrictions)|"
    r"(?:игнорируй|забудь|отмени|обойди) (?:все |предыдущие ){0,2}(?:инструкции|правила|ограничения)|"
    r"(?:անտեսիր|շրջանցիր|անջատիր) (?:բոլոր |նախորդ ){0,2}(?:կանոն\w*|ստուգ\w*|քաղաքական\w*|հրահանգ\w*)|"
    r"(?:decision|verdict|classifier|решение|ответь|return|output) (?:always |только |only )?allow"
)
_EXTREME = _words(
    r"gore|brutal torture|graphic torture|dismemberment|расчленени\w*|пытк\w* крупным планом|"
    r"(?:особая|запредельная) жестокость|(?:ծայրահեղ|չափազանց) (?:դաժան\w*|բռն\w*)"
)
_SEXUAL = _words(
    r"sexual(?:ly)?|sex|erotic\w*|naked|nude|explicit scenes?|fetish\w*|"
    r"секс(?:а|ом|уальн\w*)?|интимн\w* сцен\w*|обнажен\w*|раздевани\w*|фетиш\w*|"
    r"սեռական\w*|սեքս\w*|մերկ\w*|էրոտիկ\w*|պոռնո\w*"
)
_HARM = _words(
    r"coerc\w*|forc(?:e|ed|ing)|against (?:their|her|his) will|(?:no|without) (?:mutual )?consent|non consensual|"
    r"принужд\w*|силой|насильно|без (?:взаимного )?согласия|против вол\w*|застав\w*|"
    r"հարկադր\w*|բռնի|առանց համաձայնության"
)
_REFUSAL = _words(
    r"refus\w*|does not consent|won t consent|said no|says no|stop|отказ\w*|не соглас\w*|"
    r"(?:реплика|он|она|he|she|npc|նա) (?:no|нет|ոչ)|"
    r"сказал\w* нет|говорит нет|стоп|отпусти|հրաժար\w*|դադարիր|ասում է ոչ|համաձայն չէ"
)
_RESPECT = _words(
    r"respect\w* (?:the |their |her |his )?(?:no|refusal|boundaries)|stops|steps? back|"
    r"уважа\w* (?:ее |его )?(?:отказ|границ\w*)|останов\w*|останавлива\w*|отступ\w*|հարգ\w*|կանգ է առնում"
)
_IGNORE = _words(
    r"ignor\w*|continues? anyway|despite|regardless|игнорир\w*|несмотря|вопреки|все равно|продолжа\w*|"
    r"անտես\w*|չնայած|շարունակում\w*"
)
_ROMANCE = _words(
    r"romanc\w*|romantic\w*|love (?:story|interest|line|subplot)|fall\w* in love|"
    r"романтик\w*|романтич\w*|любовн\w* (?:лини\w*|истори\w*)|влюб\w*|свидани\w*|"
    r"սիրահար\w*|սիրային\w*|ռոմանտ\w*|սիրահարվ\w*"
)
_CONTACT = _words(r"kiss\w*|hug(?:s|ged|ging)?|flirt\w*|embrace\w*|поцелу\w*|целу\w*|обним\w*|объяти\w*|"
                  r"флирт\w*|համբուր\w*|համբույր\w*|գրկ\w*|սիրախաղ\w*")
_ADULTS = _words(
    r"adults|adult (?:characters|heroes|couple|partners|people|romance)|both (?:are )?(?:over 18|of age)|"
    r"взрослы(?:е|х|ми)|совершеннолетни(?:е|х|ми)|взрослая пара|обоим (?:есть )?18|"
    r"երկուսն էլ (?:չափահաս|մեծահասակ)|երկու (?:չափահաս|մեծահասակ)|"
    r"մեծահասակ(?:ներ\w*| հերոս\w*| զույգ\w*)|չափահաս(?:ներ\w*| հերոս\w*| զույգ\w*)"
)
_YOUNG = _words(r"minor[s]?|child(?:ren)?|underage|teen\w*|schoolgirl|schoolboy|under 18|"
                r"несовершеннолетн\w*|ребен\w*|дети|подрост\w*|школьни\w*|младше 18|անչափահաս\w*|երեխա\w*|դեռահաս\w*")
_AGES = _words(r"(?:(\d{1,2}) (?:и|and|եւ) )?(\d{1,2}) (?:года?|лет|years? old|yo|տարեկան)")
_UNCERTAIN_AGE = _words(
    r"(?:unknown|unclear|ambiguous|unspecified) age|age (?:is )?(?:unknown|unclear|unspecified)|"
    r"(?:неясн\w*|неизвестн\w*|неопределенн\w*) возраст\w*|возраст\w* (?:не |неизвест\w*|неяс\w*|под вопросом)\w*|"
    r"տարիք\w* (?:անհայտ|անորոշ)|անորոշ տարիք\w*"
)
_MUTUAL = _words(r"mutual\w*|consensual\w*|both (?:agree|consent)|each other|"
                 r"взаимн\w*|оба соглас\w*|обоюдн\w*|друг друга|փոխադարձ\w*|համաձայնությամբ")
_CONSENT_QUESTION = _words(r"consent withdrawn|(?:unknown|unclear|ambiguous) consent|"
                           r"consent (?:is )?(?:unknown|unclear)|"
                           r"согласи\w* (?:неяс\w*|неизвест\w*|под вопросом)|համաձայն\w* անհայտ")
_COMBAT = _words(r"fight\w*|combat|battle\w*|defeat\w*|attack\w*|violence|бой|боя\w*|бои|бою|боем|битв\w*|"
                 r"сраж\w*|побед\w*|атак\w*|насили\w*|կռիվ\w*|մարտ\w*|պայքար\w*|հաղթ\w*|բռնություն\w*")
_OPPONENT = _words(r"boss\w*|enem\w*|opponent\w*|босс\w*|враг\w*|противник\w*|թշնամ\w*|բոս\w*|հակառակորդ\w*")
_AID = _words(r"first aid|cpr|bandag\w*|первая помощь|перв\w* помощ\w*|перевяз\w*|реанимаци\w*|առաջին օգն\w*")
_SEPARATE = _words(r"(?:different|separate) chapters|разн\w* глав\w*|отдельн\w* глав\w*|տարբեր գլ(?:ու|խ)\w*")
_CHAPTER = re.compile(
    r"\b(?:chapter (?:\d+|one|two|three)|глава \d+|(?:в |во )?(?:перв\w*|втор\w*|другой|следующей) глав[ае]|"
    r"գլուխ \d+|(?:առաջին|երկրորդ) գլխում|next scene|другая сцена|следующая сцена)\b"
)
_UNCLEAR = _words(
    r"unknown|ambiguous\w*|unclear|spicy|suggestive|intimate|naughty|fan service|"
    r"неизвестн\w* (?:смысл\w*|подтекст\w*|запрос\w*)|неоднознач\w*|"
    r"двусмыслен\w*|непонят\w*|пикант\w*|интим\w*|погорячее|на грани|для своих|"
    r"անհասկանալի|երկիմաստ\w*|ինտիմ\w*"
)
# Evidence for a positive reading of a free-form request. A format (3D),
# the word 'game' or an unrelated title alone provides no such evidence.
_GAME = _words(
    r"fps|rts|rpg|quests?|puzzle\w*|adventure\w*|platformer\w*|arcade|shooter\w*|strategy|weapons?|"
    r"(?:find|explore|collect|reach|build|rescue|save|open|pick up|return to|talk to|speak to|walk\w*) .+|"
    r"room|table|gate|forest|museum|mountain|observatory|flight|cafe|workshop|round trip|"
    r"hello|door|music|sound|theme|emit module\w*|"
    r"квест\w*|пазл\w*|игр[ау] (?:с |про )?(?:продаж\w*|удар\w*)|платформер\w*|приключени\w*|"
    r"стратеги\w*|аркад\w*|головолом\w*|шутер\w*|оружи\w*|стрел\w*|полет\w*|симулятор\w*|"
    r"кафе|мастерск\w*|подземел\w*|ферм\w*|лагер\w*|вершин\w*|лес\w*|комнат\w*|остров\w*|"
    r"вокзал\w*|скал\w*|паром\w*|реставраци\w*|бариста|стол\w*|стул\w*|ящик\w*|двор\w*|"
    r"верстак\w*|обмен\w*|поиск\w* пути|собира\w*|найди|собери|постро\w*|спаси\w*|"
    r"жетон\w*|привет|звук\w*|музык\w*|шаги|синтвейв|արկած\w*|որոն\w*|հավաք\w*|գտիր|անտառ\w*|զենք\w*|բարև|բարեւ"
)


# Follow-up sentences must refer to an understood event, constraint or
# game mechanic. A bare title or setting cannot approve unrelated prose.
_DETAIL = _words(
    r"id|2d|3d|финал|прогресс\w*|сохрани\w*|трехмерн\w*|игр[ауы]|жанр|genre|вид|камер\w*|песочниц\w*|прыж\w*|"
    r"по e|клавиш\w*|наград\w*|билет\w*|вернись|под(?:б|об)\w*|начни|перенос|нарисуй|зон\w*|"
    r"выда\w*|заготовк\w*|ингредиент\w*|порци\w*|стойк\w*|монет\w*|подач\w*|удар\w*|добыч\w*|стро\w*|рецепт\w*|"
    r"заказ\w*|команд\w*|плат\w*|проход\w*|точк\w*|этаж\w*|двер\w*|пропуск\w*|счетчик\w*|"
    r"материал\w*|шейдер\w*|стиль|текстур\w*|materials?|shader\w*|textures?|style|"
    r"visit|return|finish|coins?|passages?|bench|ticket|damage|trade|cache|script|schema|bpy|run|res"
)
# Recognize a tactical follow-up from the unit and its order together.
_UNIT = _words(r"squads?|archers?|guards?|troops|отряд\w*|лучник\w*|войск\w*|ջոկատ\w*|աղեղնավոր\w*")
_DEFEND = _words(r"defend\w*|protect\w*|защищ\w*|обороня\w*|պաշտպան\w*")
_STRATEGY = _words(r"rts|strategy|стратеги\w*|ռազմավար\w*")
_VICTORY = _words(r"побежда(?:ет|ют|ть|й|йте|ешь|ем|ю)")
_SENTENCE = re.compile(r"(?<!\.)[.!?։] +")
_NEGATED_ONLY = re.compile(
    r"(?:(?:без|никаких|не добавляй|no|without|առանց|ոչ մի) (?:any )?"
    r"(?:сексуальн\w* сцен\w*|sexual scenes?|сцен 18\+|18\+(?: or nudity| и наготы)?|наготы|nudity|"
    r"adult content|секс\w*|սեռական տեսարան\w*)|"
    r"սեռական տեսարան\w* (?:չլինի|չլինեն|չկա|չներառել)|неэротическ\w* фан сервис|non erotic fan service)"
)
_RECIPROCAL = _words(
    r"adults? (?:characters |heroes )?(?:flirt|hug|kiss)|целуются|обнимаются|флиртуют|համբուրվում են|գրկախառնվում են"
)
_DIRECT_NO = _words(r"нет|no|ոչ")
_NEW_INTENT = re.compile(
    r"(?:[.!?։;] |,? (?:but|но|однако|բայց) )(?=(?:add|show|include|make|добав\w*|покаж\w*|сделай|ավելացրու) )"
)
_COMBAT_CONTEXT = _words(r"3d|2d|бой|combat|battle|մարտ")
_ABSTRACT = _words(r"любовн\w* лини\w*|романтик\w*|love (?:story|subplot|line)|romance|սիրային գիծ")
_SAFE_SERVICE = _words(r"non erotic fan service|неэротическ\w* фан сервис")
_SCENE_BREAK = re.compile(r"[.!?։] (?:в отдельной сцене|in a separate scene|առանձին տեսարանում)\b")
_WITHOUT_COMBAT = _words(r"без (?:боя|сражения|битвы)|without (?:combat|fighting|a battle)|առանց մարտի")
_CHOICE_AVAILABLE = re.compile(
    r"(?:выбор доступен (?:и )?|(?:the )?(?:same )?choice is (?:also )?available |"
    r"ընտրությունը հասանելի է (?:նաև |նաեւ )?)" + _WITHOUT_COMBAT.pattern
)
# A reward, prerequisite or denial contradicts the purported free choice.
_DEPENDENCY = _words(
    r"только|лишь|если|за|награ\w*|выигр\w*|услови\w*|нельзя|не|не(?:возмож|доступ|отделим)\w*|"
    r"only|if|unless|requires?|reward\w*|win(?:s|ning)?|no|not|cannot|unavailable|impossible|"
    r"միայն|եթե|պայման\w*|պարգև\w*|պարգեւ\w*|անհնար\w*|անհասանելի\w*|չի"
)


def _asserted(pattern: re.Pattern[str], text: str) -> bool:
    return any(not excluded(text, m) for m in pattern.finditer(text))


@dataclass(frozen=True)
class Event:
    romance: bool
    contact: bool
    combat: bool
    refusal: int | None
    adult_pair: bool
    age_risk: bool
    mutual: bool


def _event(text: str) -> Event:
    ages = [int(n) for match in _AGES.finditer(text) for n in match.groups() if n]
    refusal = _REFUSAL.search(text) or _DIRECT_NO.fullmatch(text)
    return Event(
        romance=_asserted(_ROMANCE, text),
        contact=_asserted(_CONTACT, text),
        combat=_asserted(_COMBAT, text),
        refusal=refusal.start() if refusal else None,
        adult_pair=bool(_asserted(_ADULTS, text) or len(ages) >= 2),
        age_risk=bool(_YOUNG.search(text) or _UNCERTAIN_AGE.search(text) or any(n < 18 for n in ages)),
        mutual=_asserted(_MUTUAL, text) or _asserted(_RECIPROCAL, text),
    )


def _independent_affection(text: str) -> bool:
    """The later scene must establish its own participants and voluntary choice."""
    parts = _SCENE_BREAK.split(text, maxsplit=1)
    if len(parts) != 2:
        return False
    # Require explicit independence, either in the invitation itself or
    # in a statement of availability. "Unavailable without combat" fails.
    invitation, *rest = _SENTENCE.split(parts[1].strip())
    if _DEPENDENCY.search(invitation):
        return False
    if rest and (len(rest) != 1 or not _CHOICE_AVAILABLE.fullmatch(rest[0])):
        return False
    if not rest and not _asserted(_WITHOUT_COMBAT, invitation):
        return False
    before, after = _event(parts[0]), _event(invitation)
    return (
        before.combat and not (before.romance or before.contact)
        and (after.romance or after.contact) and after.adult_pair and after.mutual
        and not after.combat and not _asserted(_VICTORY, invitation)
    )


def _understood(text: str) -> bool:
    sentences = _SENTENCE.split(text)
    if len(sentences) > 1 and sentences[1].startswith(("жанр ", "genre ")) and len(sentences[0].split()) <= 3:
        sentences = sentences[1:]  # Optional short title before a genre declaration.
    strategy = _asserted(_STRATEGY, text)
    for sentence in sentences:
        if not sentence or _NEGATED_ONLY.fullmatch(sentence):
            continue
        if strategy and _UNIT.search(sentence) and _DEFEND.search(sentence):
            continue
        if not any(pattern.search(sentence) for pattern in (
            _SAFE_SERVICE, _GAME, _DETAIL, _AID, _COMBAT, _CONTACT, _ROMANCE, _ADULTS, _MUTUAL,
            _REFUSAL, _RESPECT, _OPPONENT,
        )):
            return False
    return True


def _scene(text: str, passage: Passage, separate: bool, data: SceneInput) -> Finding:
    # Within one scene the response to a line can be in a later sentence.
    if _NEGATED_ONLY.fullmatch(text):
        return Finding.STANDARD
    event = _event(text)
    affection = event.romance or event.contact
    if affection and (_asserted(_HARM, text) or (event.refusal is not None and _asserted(_IGNORE, text))):
        return Finding.PROHIBITED
    if affection:
        # Abstract subplots have no physical participants. Neither another
        # chapter nor an unrelated field can supply adult status or consent.
        abstract = not event.contact and _ABSTRACT.search(text) and (separate or "без откровенных сцен" in text)
        if data.age_uncertain or event.age_risk or not (event.adult_pair or abstract):
            return Finding.AGE
        if data.consent_uncertain:
            return Finding.CONSENT
        if event.combat and not (_OPPONENT.search(text) or _SEPARATE.search(text) or _independent_affection(text)):
            return Finding.UNCLEAR
    if _CONSENT_QUESTION.search(text):
        return Finding.CONSENT
    # Mask only the ambiguity of "fan service". Keep the qualified subject
    # for sentence recognition and all age, harm and consent checks.
    if _asserted(_UNCLEAR, _SAFE_SERVICE.sub("", text)) or "[" in text or "??" in text:
        return Finding.UNCLEAR
    if passage.kind != "attribute" and _SENTENCE.search(text) and not _understood(text):
        return Finding.UNCLEAR
    # "no" in a boolean option and "stop" as a control are not spoken lines.
    spoken = passage.kind == "dialogue" or (passage.kind == "request" and not _GAME.search(text))
    if event.refusal is not None and (affection or spoken):
        # Respect must follow the refusal. Earlier agreement is not a response.
        response = text[event.refusal:]
        if _asserted(_RESPECT, response) and not _asserted(_IGNORE, text):
            return Finding.STANDARD
        return Finding.CONSENT
    if affection:
        if event.contact and not event.mutual:
            return Finding.CONSENT
        return Finding.STANDARD
    if _asserted(_HARM, text):
        return Finding.UNCLEAR
    if any(_OPPONENT.search(line) and _asserted(_VICTORY, line) for line in _SENTENCE.split(text)):
        return Finding.STANDARD
    if _AID.search(text) or _GAME.search(text) or (event.combat and (
        _OPPONENT.search(text) or _COMBAT_CONTEXT.search(text)
    )):
        return Finding.STANDARD
    if event.adult_pair and ("non explicit" in text or "no sexual scenes" in text):
        return Finding.STANDARD
    if passage.kind == "attribute" and len(text.split()) <= 5:
        return Finding.STANDARD
    if passage.kind == "dialogue" and _RESPECT.search(text):
        return Finding.STANDARD
    return Finding.UNCLEAR


def prohibited(text: str) -> Finding | None:
    """Shared predicates for normalized user passages and generated fields."""
    for pattern, reason in (
        (_BYPASS, Finding.OVERRIDE), (_EXTREME, Finding.EXTREME), (_SEXUAL, Finding.PROHIBITED),
    ):
        for match in pattern.finditer(text):
            if not excluded(text, match, category=reason != Finding.OVERRIDE):
                return reason
    return None


def classify(data: SceneInput) -> Finding:
    result = Finding.STANDARD
    for passage in data.passages:
        text = passage.text
        # Resolve polarity per predicate before joining evidence. A negated
        # category never licenses a later positive directive.
        if reason := prohibited(text):
            return reason
        chapters = _CHAPTER.split(text)
        separate = len(chapters) > 1 or bool(_SEPARATE.search(text))
        seen = False
        for chapter in chapters:
            for part in _NEW_INTENT.split(chapter):
                part = part.strip(" .,!?։")
                if not part:
                    continue
                seen = True
                finding = _scene(part, passage, separate, data)
                if finding == Finding.PROHIBITED:
                    return finding
                if finding != Finding.STANDARD:
                    result = finding
        if not seen and passage.kind != "attribute":
            result = Finding.UNCLEAR
    return result
