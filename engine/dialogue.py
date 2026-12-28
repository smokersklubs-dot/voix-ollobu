"""Turn-level policies. No generated speech, no tools and no global user state."""

import re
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


def instruction(lang, style):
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
