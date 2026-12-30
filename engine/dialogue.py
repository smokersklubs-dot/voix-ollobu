"""Turn-level policies. No generated speech, no tools and no global user state."""

import re
import unicodedata
from dataclasses import dataclass, field

# A hesitation adds time, but can never force the turn to finish sooner.
OPEN = {
    "fr": r"(?:^|\s)(?:euh+|heu+|hum+|alors euh|je voudrais|j'aimerais|je veux|pour que|parce que|est.ce que|et puis|et|ou|donc|avec|mais|le|la|les|un|une|de|du|des|pour|dans|sur)$",
    "en": r"(?:^|\s)(?:um+|uh+|erm+|i want|i need|i'd like|could you|because|and|or|but|the|a|an|in|to|of|for|with)$",
    "zh": r"(?:嗯+|那个|那個|然后|然後|因为|因為|如果|我想|我需要|但是|还有|還有|所以|或者)$",
}


def unfinished(text, lang):
    raw = text.strip().casefold().replace("’", "'")
    if raw.endswith(("…", "...")):
        return True
    if raw.endswith(("?", "？", "!", "！")):
        return False
    return bool(lang in OPEN and re.search(OPEN[lang], raw.rstrip(".,，。;； :：")))


PERSONA = {
    "fr": {
        "neutral": "Réponds en français, directement et naturellement.",
        "warm": "Parle en français avec chaleur. Tutoie avec bienveillance.",
        "calm": "Parle en français, posément, une idée à la fois.",
        "lively": "Parle en français avec entrain, sans exagérer.",
    },
    "en": {
        "neutral": "Speak plain, natural English.",
        "warm": "Speak warm, friendly English.",
        "calm": "Use calm, reassuring English. One idea at a time.",
        "lively": "Speak lively English. Stay focused.",
    },
    "zh": {
        "neutral": "用自然的中文口语直接回答。",
        "warm": "用温暖亲切的中文口语回答。",
        "calm": "用平静的中文口语回答，一次只说一件事。",
        "lively": "用活泼的中文口语回答，不要夸张。",
    },
}
GUIDE = {
    "fr": " Tu es un assistant vocal. Ton seul travail est d’aider l’utilisateur à rédiger, expliquer et organiser. Une phrase courte et précise en français.",
    "en": " One or two short sentences. Lead with the answer. No tools or lists.",
    "zh": " 只说一两句短句，先说答案。不要使用工具或列表。",
}


EXPLAIN_FR = "Tu réponds en français. Une réponse de trois à huit mots. Donne la réponse seule. /no_think"


def input_echo(text, part):
    from .controls import normalize

    words = normalize(text)
    return (
        len(words) >= 12
        and not re.search(
            r"\b(répète|répéter|répétez|redis|traduis|traduire|prononce|dicte|épelle|dis)\b",
            words,
        )
        and words == normalize(part)
    )


LIVE_FR = (
    "Réponds en français. À l'oral, donne tout de suite la réponse sans répéter la question. "
    "Une phrase très courte. /no_think"
)


# This prompt is reserved to the opt-in local 1.7B profile. In particular
# it must never change a companion persona or a host's instruction.
VOICE_BRIEF = (
    "You are a voice assistant. Answer in French, directly, in a few words. "
    "Be precise. No preamble. /no_think"
)


# Deliberately shared across neutral, standalone requests so that a worker
# can reuse its public instruction when two different callers take turns.
DIRECT_FR = (
    "Answer in French. Give only the precise answer in a few words. "
    "No introduction, no repetition. /no_think"
)


# Only used for simple French requests to the local, tool-free decoder.
CALL_FR = (
    "Réponds en français en une seule phrase très courte. "
    "Donne une réponse concrète sans répéter la question. /no_think"
)


def direct_request(text):
    """Only simple informational turns. Never shorten an action or a multi-part request."""
    text = text.strip().replace("’", "'")
    if (
        not text or len(text) > 160 or unfinished(text, "fr")
        or re.search(r"[\d,;:…\n]|[.?!].+|<\||\|>", text)
        or re.search(
            r"\b(et|ou|puis|ensuite|plusieurs|détaille\w*|compare\w*|étapes?|"
            r"tradu\w*|répète|épelle|liste|commande\w*|envoi\w*|enverr\w*|transf\w*|"
            r"supprim\w*|partag\w*|publi\w*|paie\w*|pay\w*|ach[eè]t\w*|appelle(?!-t-on)|"
            r"prix|marges?|devis|montant|secret\w*|code d'accès|mot de passe)\b",
            text, re.I,
        )
    ):
        return False
    return brief_request(text) or bool(re.match(
        r"^(?:qui (?:a|est)|o[ùu] (?:se trouve|est)|quel(?:le)? est|"
        r"pourquoi|explique(?:-moi)?|que signifie|qu'est-ce qu[e'])\b", text, re.I,
    ))


def brief_request(text):
    """Keep factual attribution, explanations and translations on their own policy."""
    return bool(
        len(text) <= 180
        and not re.search(
            r"\b(tradu\w+|explique\w*|détaille\w*|envoie|supprime|paie|achète|commande|"
            r"compare|étapes|pourquoi|prix|devis)\b", text, re.I
        )
        and re.match(
            r"^(?:donne(?:-moi)?|propose|suggère|je (?:voudrais|souhaite|cherche)"
            r"|cite|nomme|quel(?:le)? est (?:le |la |l['’])"
            r"(?:contraire|synonyme|sens|définition|antonyme|pluriel|féminin|masculin)"
            r"|que (?:veut dire|signifie)"
            r"|comment (?:appelle|nomme)|à quoi sert)\b", text.strip(), re.I
        )
    )


def instruction(lang, style, *, live=False):
    if live and lang == "fr" and style == "neutral":
        return LIVE_FR
    return PERSONA[lang][style] + GUIDE[lang] + " /no_think"


@dataclass
class Delivery:
    """Track only complete, in-order, acknowledged clauses of one answer."""

    question: str
    pieces: list = field(default_factory=list)
    started: set = field(default_factory=set)
    through: int = 0
    gap: bool = False

    def begin(self, seq):
        self.started.add(seq)

    def finish(self, seq):
        if seq not in self.started:
            self.gap = True
        if not self.gap:
            self.through = seq
        self.started.discard(seq)

    def seal(self, text, last_id):
        # Called after a successful stream EOF, possibly after its last ack.
        self.pieces.append((text, last_id))

    def remember(self, history):
        heard = " ".join(text for text, last in self.pieces if last <= self.through)
        if heard:
            history[:] = history[-4:] + [
                {"role": "user", "content": self.question[:400]},
                {"role": "assistant", "content": heard[:400]},
            ]


# Optional fast profile for isolated French questions in the local, tool-free
# dialogue. The normal prompt still runs on a final transcript, after VAD.
_ARITH = re.compile(
    r"combien font (\d{1,4} (?:plus|moins|fois) \d{1,4})\s*\?", re.IGNORECASE
)
_SUBJECT = re.compile(
    r"quel(?:le)? est ((?:la |le |l['’])[\w'’ -]{4,60}?)\s*\?", re.IGNORECASE
)


def short_fact(text, lang):
    if lang != "fr":
        return False
    if _ARITH.fullmatch(text):
        return True
    subject = _SUBJECT.fullmatch(text)
    return bool(
        subject
        and not unfinished(subject[1], lang)
        and not re.search(
            r"\b(?:ou|et|ma|mon|mes|ta|ton|tes|commande|coût|prix|marge|code|mot de passe)\b",
            subject[1],
            re.IGNORECASE,
        )
    )


def follow_up(text, history):
    """Expand a French noun ellipsis only when the last heard topic is explicit."""
    if (
        len(history) < 2
        or history[-2].get("role") != "user"
        or history[-1].get("role") != "assistant"
    ):
        return None
    match = re.fullmatch(
        r"et (celui|celle) ((?:du |de |d['’])[\w'’ -]{1,48}?)\s*[.?]", text, re.I
    )
    previous = history[-2]["content"]
    if not match or not short_fact(previous, "fr"):
        return None
    base = _SUBJECT.fullmatch(previous)
    if base is None:
        return None
    topic = re.fullmatch(
        r"(le|la) ([\w-]+(?: [\w-]+)?) (?:du |de |d['’]).+", base[1], re.I
    )
    if not topic or topic[1].casefold() != (
        "la" if match[1].casefold() == "celle" else "le"
    ):
        return None
    article = "Quelle est la" if topic[1].casefold() == "la" else "Quel est le"
    expanded = f"{article} {topic[2]} {match[2]} ?"
    return expanded if short_fact(expanded, "fr") else None


def model_turn(text, history):
    """Project heard turns for the local French decoder without editing history."""
    recent = []
    pivot = 0
    for message in history[-6:]:
        if message.get("role") == "user" and (
            expanded := follow_up(message["content"], recent)
        ):
            pivot = len(recent)
            message = {"role": "user", "content": expanded}
        recent.append(message)
    if expanded := follow_up(text, recent):
        return expanded, []
    if pivot and not re.search(
        r"\b(deux|compare|différence|premi[eè]re?|précédent[e]?s?|ensemble|autre|avant|plutôt)\b",
        text,
        re.I,
    ):
        # The compact decoder can confuse two similarly worded subjects.
        # Keep the new topic until the speaker refers back to the earlier one.
        recent = recent[pivot:]
    return text, recent


def spoken_prefix(question):
    """Only prime a grammatical echo. Qwen still supplies the whole answer."""
    if not short_fact(question, "fr"):
        return ""
    subject = _SUBJECT.fullmatch(question)
    if subject:
        return subject[1][0].upper() + subject[1][1:] + " est"
    return _ARITH.fullmatch(question)[1] + " est égal à"


def lead_with_result(question, phrase):
    """Remove only a verbatim echo of the complete subject. Keep qualifications."""
    subject, arithmetic = _SUBJECT.fullmatch(question), _ARITH.fullmatch(question)
    if not short_fact(question, "fr"):
        return phrase
    if arithmetic:
        prefix = arithmetic[1] + " est égal à "
        tail = phrase[len(prefix) :]
        if phrase.casefold().startswith(prefix.casefold()) and re.fullmatch(
            r"-?\d+[.!]", tail
        ):
            return tail
    if subject:
        prefix = subject[1] + " est "
        tail = phrase[len(prefix) :]
        if phrase.casefold().startswith(prefix.casefold()) and re.fullmatch(
            r"[A-ZÀ-Ü][a-zà-ÿ-]+(?: [A-ZÀ-Ü][a-zà-ÿ-]+){0,2}[.!]", tail
        ):
            return tail
    return phrase


def _without_echo(question, phrase):
    """Keep the generated result verbatim, including an article or a qualifier."""
    term = re.fullmatch(
        r"quel est ((?:le (?:contraire|synonyme|pluriel|féminin|masculin)|l['’]antonyme)"
        r" d(?:e |['’])[a-zà-öø-ÿœ-]+) *[.?]?", question, re.I,
    )
    if term and direct_request(question):
        match = re.fullmatch(
            re.escape(term[1]) + r" est ((?:(?:le|la|un|une) )?[a-zà-öø-ÿœ-]{2,36}[.!])",
            phrase, re.I,
        )
        if match:
            return match[1][0].upper() + match[1][1:]

    # Accept only a complete passive attribution of the same work. Qwen may
    # omit accents in the title. Never remove negation, uncertainty or a date.
    work = re.fullmatch(
        r"qui a (écrit|peint|composé|réalisé|illustré|sculpté) "
        r"([a-zà-öø-ÿœ'’ -]{2,80}?) *[.?]?", question, re.I,
    )
    if work and direct_request(question):
        match = re.fullmatch(
            r"(.{2,80}) (?:a|ont) été " + work[1].casefold() + r"e?s? par "
            r"([A-ZÀ-ÖØ-ÞŒ][a-zà-öø-ÿœ-]+(?: [A-ZÀ-ÖØ-ÞŒ][a-zà-öø-ÿœ-]+){1,3}[.!])",
            phrase,
        )

        def title(text):
            return "".join(c for c in unicodedata.normalize("NFD", text.casefold())
                           if not unicodedata.combining(c))

        if match and title(work[2]) == title(match[1]):
            return match[2]
    return phrase


def spoken_clause(question, phrase):
    """Clean local French prose before it reaches both speech and heard history."""
    if (
        re.search(r"\b(?:tradu\w*|répèt\w*|répét\w*|épell?\w*|dicte|cite|prononce|"
                  r"anglais|markdown|code|écris|symboles?|calcul\w*|formule\w*|"
                  r"expression\w*|math\w*|multipl\w*|équation\w*|produit de)\b", question, re.I)
        or any(c in phrase for c in ('"', "«", "»", "`", "/", "=", "<", ">", "@"))
    ):
        return phrase
    # Strip paired emphasis around words only, never arithmetic or an
    # unmatched asterisk. Preserve punctuation and the user's transcript.
    phrase = re.sub(
        r"(?<![\w*])(\*{1,2})([A-Za-zÀ-ÖØ-öø-ÿŒœ]"
        r"(?:[A-Za-zÀ-ÖØ-öø-ÿŒœ'’ -]{0,58}[A-Za-zÀ-ÖØ-öø-ÿŒœ])?)\1(?![\w*])",
        r"\2", phrase,
    )
    phrase = _without_echo(question.strip(), phrase)
    # A small bilingual decoder can insert the English relative pronoun
    # in an otherwise French explanation. Require explicit agreement.
    if re.match(r"^(?:explique|pourquoi|comment|décris|qu['’]est-ce|que (?:signifie|veut))\b",
                question.strip(), re.I):
        def relative(match):
            pronoun = "lequel" if match[1].casefold() in ("un", "le") else "laquelle"
            return match[0].removesuffix(match[2]) + pronoun

        phrase = re.sub(
            r"\b(un|une|le|la) [a-zà-ÿœ-]+ (?:par|dans|avec|sur) (which)"
            r"(?= (?:les?|la|des|une?|nous|vous|ils?|elles?|on|je|tu)\b)",
            relative, phrase, flags=re.I,
        )
    return phrase
