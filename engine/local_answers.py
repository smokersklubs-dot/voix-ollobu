"""Small, read-only French answers. Only public CLDR metadata is shared."""

import re
import unicodedata
from functools import lru_cache

from babel import Locale
from babel.languages import get_official_languages

_NUMBERS = {
    word: n
    for n, word in enumerate(
        [
            "zéro",
            "un",
            "deux",
            "trois",
            "quatre",
            "cinq",
            "six",
            "sept",
            "huit",
            "neuf",
            "dix",
            "onze",
            "douze",
            "treize",
            "quatorze",
            "quinze",
            "seize",
        ]
    )
}
_OPERAND = r"(0|[1-9][0-9]{0,3}|[a-zé]+)"
_CALCULATION = re.compile(
    r"(?:combien (?:font|fait|ça fait)|que (?:font|fait)|ça fait combien) "
    + _OPERAND
    + r"(?: (plus|moins|fois|multiplié par|divisé par|x|-) | *([+×÷*/−]|(?<=[0-9])[x-](?=[0-9])) *)"
    + _OPERAND
)
_LANGUAGE = re.compile(
    r"(?:quelles? langues? (?:parle(?:[ -]t[ -]|nt[ -])on|on parle)|on parle quelles? langues?"
    r"|quelle est la langue(?: officielle)?|quelles sont les langues(?: officielles)?) (.+)"
)
_TOPIC = re.compile(
    r"quelle est la (?:capitale|population|superficie|monnaie|langue(?: officielle)?) (.+)"
)
_PLACE = re.compile(r"(de l'|de la |du |des |d'|de |en |au |aux |à )(.+)")
_REFERENCE = {
    "dans ce pays",
    "de ce pays",
    "dans ce territoire",
    "de ce territoire",
    "là-bas",
}


def _normalize(text):
    if not isinstance(text, str) or len(text) > 180:
        return ""
    text = (
        unicodedata.normalize("NFC", text)
        .casefold()
        .replace("’", "'")
        .replace("‑", "-")
    )
    return re.sub(r" *[?.]$", "", " ".join(text.split()))


def _calculate(match):
    left, word, symbol, right = match.groups()
    a, b = (int(s) if s.isdecimal() else _NUMBERS.get(s) for s in (left, right))
    if a is None or b is None:
        return None
    operator = word or symbol
    if operator in ("plus", "+"):
        return a + b
    if operator in ("moins", "-", "−"):
        return a - b
    if operator in ("fois", "multiplié par", "x", "×", "*"):
        return a * b
    if operator in ("divisé par", "÷", "/") and b and a % b == 0:
        return a // b
    return None


@lru_cache(maxsize=1)
def _catalogue():
    fr = Locale.parse("fr")
    places = {}
    for code, label in fr.territories.items():
        if len(code) == 2 and code.isalpha():
            key = _normalize(label).replace("-", " ")
            places[key] = (code, label) if key not in places else None
    return places, fr.languages


def _place(complement):
    match = _PLACE.fullmatch(complement)
    if not match:
        return None
    prefix, name = match.groups()
    entry = _catalogue()[0].get(name.replace("-", " "))
    if entry:
        code, label = entry
        return code, prefix.replace("'", "’") + label
    return None


def _question(pair):
    if len(pair) != 2 or not all(isinstance(item, dict) for item in pair):
        return ""
    user, assistant = pair
    answer = assistant.get("content")
    if (
        user.get("role") != "user"
        or assistant.get("role") != "assistant"
        or not isinstance(answer, str)
        or not answer.strip()
    ):
        return ""
    return _normalize(user.get("content"))


def _last_place(history):
    # Follow the consecutive played user questions, not assistant prose.
    # An unrelated, incomplete or ambiguous pair resets the public topic.
    place = None
    can_continue_topic = False
    for i in range(len(history) % 2, len(history), 2):
        question = _question(history[i:i + 2])
        topic = _TOPIC.fullmatch(question)
        language = _LANGUAGE.fullmatch(question)
        if language and language[1] in _REFERENCE:
            # A language reference retains the country, not the ellipsis topic.
            can_continue_topic = False
        elif topic:
            place = _place(topic[1])
            can_continue_topic = bool(place)
        elif language:
            place = _place(language[1])
            can_continue_topic = False
        elif question.startswith("et celle ") and can_continue_topic:
            place = _place(question.removeprefix("et celle "))
            can_continue_topic = bool(place)
        else:
            place = None
            can_continue_topic = False
    return place


def place_turn(text, history):
    """Project unambiguous French place corrections, without changing heard text."""
    def label(query):
        match = re.fullmatch(r"quelle est la capital (.+)", _normalize(query))
        if not match or not (place := _place(match[1])):
            return query
        return "Quelle est la capitale " + place[1] + " ?"

    def project(query, heard):
        # "Et pour la Finlande ?", "Non, je voulais dire le Canada."
        # Reuse only a closed topic and a public name, never assistant prose.
        match = re.fullmatch(
            r"(?:et pour |(?:non,? )?je (?:voulais dire|parlais de) |non,? )"
            r"(la |le |les |l')(.+)", _normalize(query),
        )
        if not match:
            return label(query)
        previous = _question(heard[-2:])
        if not _last_place(heard):
            return query
        prefix = {"la ": "de la ", "le ": "du ", "les ": "des ", "l'": "de l'"}[match[1]]
        place = _place(prefix + match[2])
        if not place:
            return query
        if topic := _TOPIC.fullmatch(previous):
            stem = previous[:topic.start(1)]
            return stem.capitalize() + place[1] + " ?"
        if _LANGUAGE.fullmatch(previous):
            return "Quelles sont les langues officielles " + place[1] + " ?"
        return query

    # Preserve the SDK transcript and the heard history. A financial question
    # about capital, an unknown name or an assistant message is never changed.
    projected = []
    for turn in history:
        if turn.get("role") == "user" and isinstance(turn.get("content"), str):
            turn = dict(turn, content=project(turn["content"], projected))
        projected.append(turn)
    return project(text, projected), projected


@lru_cache(maxsize=1)
def _language_names():
    return frozenset(_normalize(name) for name in _catalogue()[1].values())


def translation_followup(text, history):
    """Resolve a change of target language after an explicit short translation."""
    follow = re.fullmatch(r"et en ([a-zà-ÿ-]+)", _normalize(text))
    if not follow or follow[1] not in _language_names():
        return None
    # Look back only through contiguous, played changes of target language.
    while history:
        query = _question(history[-2:])
        if other := re.fullmatch(r"et en ([a-zà-ÿ-]+)", query):
            if other[1] not in _language_names():
                return None
            history = history[:-2]
            continue
        if not query:
            return None
        # Keep spelling and capitalization of the user's own expression.
        original = " ".join(history[-2]["content"].split())
        source = re.fullmatch(
            r"tradui[st] ([a-zà-ÿ'’-]+(?: [a-zà-ÿ'’-]+){0,4}) en ([a-zà-ÿ-]+) ?[?.]?",
            original, re.I,
        )
        if not source or _normalize(source[2]) not in _language_names():
            return None
        return f"Traduis « {source[1]} » en {follow[1]}."
    return None


def public_topic(text):
    match = _TOPIC.fullmatch(_normalize(text))
    return bool(match and _place(match[1]))


def verified_place_reference(text, history):
    """Only substitute a compact read for a full one on a closed country reference."""
    from .dialogue import follow_up

    if not history or not public_topic(_question(history[-2:])):
        return False
    expanded = follow_up(text, history)
    return bool(expanded and public_topic(expanded))


def _suggestions():
    """Closed spoken grammar. A repeated boundary sound may merge in ASR."""
    pairs = {}
    for noun in ("plat", "recette", "spécialité", "monument", "ville", "lieu",
                 "dessert", "boisson", "sport", "festival"):
        for modifier in ("typique", "local", "locale", "du pays", "de ce pays",
                         "de ce territoire", "là-bas"):
            phrase = f"{noun} {modifier}"
            pairs[phrase] = phrase
            if " " not in modifier:
                pairs[noun + modifier] = phrase
                if noun[-1] == modifier[0]:
                    pairs[noun + modifier[1:]] = phrase
    return pairs


_SUGGESTIONS = _suggestions()


def contextual_request(text, history):
    """Expand a narrow place reference from heard, contiguous pairs only.

    Keep comparisons, constraints and all ambiguous history with the decoder.
    A language follow-up can point back one more pair. Never extract entities
    from assistant text, which can contain invented or unrelated countries.
    """
    query = _normalize(text)
    request = re.fullmatch(
        r"((?:propose|suggère|donne|cite)(?:-moi)? (?:un|une) )(.+)", query,
    )
    if not request or not (phrase := _SUGGESTIONS.get(request[2])):
        return None
    if phrase != request[2]:
        text = request[1] + phrase
    if asks_about_last_place(_question(history[-2:])):
        history = history[:-2]
    place = _last_place(history)
    if not place:
        return None
    # Label from the public, fixed CLDR set. Do not copy previous instructions.
    country = Locale.parse("fr").territories[place[0]]
    return f"{text.rstrip(' .?!')} ({country}) ?"


def _languages(place):
    code, complement = place
    labels = _catalogue()[1]
    names = []
    tags = dict.fromkeys(tag.split("_")[0] for tag in get_official_languages(code))
    for tag in tags:
        # Script variants of one language are a single spoken name.
        label = labels.get(tag)
        if not label:
            return None
        vowel = unicodedata.normalize("NFD", label)[0] in "aeiou" or label.startswith(
            "hé"
        )
        names.append(("l’" if vowel else "le ") + label)
    if not names:
        return None
    if len(names) == 1:
        phrase = f"{names[0]} est une langue officielle {complement}."
    else:
        listing = ", ".join(names[:-1]) + " et " + names[-1]
        phrase = f"{listing} sont des langues officielles {complement}."
    return "cldr", phrase[0].upper() + phrase[1:]


def asks_about_last_place(text):
    question = _LANGUAGE.fullmatch(_normalize(text))
    return bool(question and question[1] in _REFERENCE)


def resolve(text, history) -> tuple[str, str] | None:
    """Resolve a complete question or defer. The caller supplies one call's played pairs."""
    question = _normalize(text)
    calculation = _CALCULATION.fullmatch(question)
    if calculation:
        result = _calculate(calculation)
        return ("arithmetic", f"{result}.") if result is not None else None
    language = _LANGUAGE.fullmatch(question)
    if not language:
        return None
    complement = language[1]
    place = _last_place(history) if complement in _REFERENCE else _place(complement)
    return _languages(place) if place else None
