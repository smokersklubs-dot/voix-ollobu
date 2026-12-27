"""Small, closed vocabulary for controls in the current call. No tool execution."""

import re
import unicodedata

# Exact normalized matches only. A question with more words goes to dialogue.
PHRASES = {
    "fr": {
        "identity": (
            "Qui es-tu",
            "Comment t’appelles-tu",
            "Que fais-tu en ce moment",
            "Tu fais quoi",
            "Qui êtes-vous",
            "Comment vous appelez-vous",
            "Tu es qui",
        ),
        "contact": (
            "Tu m'entends",
            "Est-ce que tu m'entends",
            "Vous m'entendez",
            "Est-ce que vous m'entendez",
            "Est-ce que le micro fonctionne",
        ),
        "repeat": (
            "Répète",
            "Répète s'il te plaît",
            "Peux-tu répéter",
            "Répète ta dernière réponse",
            "Tu peux répéter",
        ),
        "stop": ("Stop", "Arrête de parler", "Attends", "Une seconde"),
        "help": ("Comment te faire répéter", "Comment je peux te faire répéter"),
    },
    "en": {
        "identity": ("Who are you", "What are you doing", "What is your name"),
        "contact": (
            "Can you hear me",
            "Can you hear me now",
            "Is my microphone working",
        ),
        "repeat": (
            "Repeat that",
            "Say that again",
            "Can you repeat that",
            "Please repeat",
            "Could you repeat that",
        ),
        "stop": ("Stop", "Wait", "Hold on", "One second"),
        "help": ("How can I make you repeat that", "How do I make you repeat that"),
    },
    "zh": {
        "identity": ("你是谁", "你是誰", "你叫什么名字", "你在做什么"),
        "contact": (
            "你能听到我吗",
            "能听见我吗",
            "你能听见我说话吗",
            "你听得到吗",
            "你能聽到我嗎",
        ),
        "repeat": ("再说一遍", "重复一下", "请再说一遍", "再說一遍"),
        "stop": ("停", "别说了", "等一下", "等一等"),
        "help": ("怎么让你再说一遍",),
    },
}
RESPONSES = {
    "fr": {
        "identity": "Je suis Ollobu, ton assistant vocal. Je peux t’aider à rédiger ou à réfléchir à un projet.",
        "contact": "Oui, je t’entends.",
        "repeat": "Je n’ai encore rien dit en entier.",
        "help": "Dis simplement « répète ».",
    },
    "en": {
        "identity": "I'm Ollobu, your voice assistant. I can help you write or think through an idea.",
        "contact": "Yes, I can hear you.",
        "repeat": "I haven't finished a reply yet.",
        "help": "Just say, repeat that.",
    },
    "zh": {
        "identity": "我是你的语音助手，可以帮你写作和整理想法。",
        "contact": "能听见。",
        "repeat": "我还没有说完一句话。",
        "help": "你可以说，再说一遍。",
    },
}
DEFAULTS = {"fr": "ff_siwis", "en": "af_heart", "zh": "zf_xiaobei"}


def normalize(text):
    return re.sub(
        r"[\W_]+", " ", unicodedata.normalize("NFKC", text).casefold()
    ).strip()


def match(text, lang):
    candidate = normalize(text)
    if lang == "zh":
        candidate = candidate.replace(" ", "")
    for name, phrases in PHRASES.get(lang, {}).items():
        if any(normalize(phrase) == candidate for phrase in phrases):
            return name
    return None


def resolve(name, lang, history):
    if name == "stop":
        return ""
    if name == "repeat" and history and history[-1].get("role") == "assistant":
        return history[-1]["content"]
    return RESPONSES[lang][name]
