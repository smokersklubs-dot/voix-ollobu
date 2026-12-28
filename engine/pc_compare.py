"""One fixed three-language comparison for the user's own Ollama instance."""

import math
import statistics
import unicodedata
from dataclasses import dataclass

from .dialogue import instruction
from .pc import DEADLINE
from .pc_ollama import SUPPORTED, OllamaGPU


@dataclass(frozen=True)
class Probe:
    lang: str
    question: str
    expected: str
    history: tuple[str, str] | None = None
    alternatives: tuple[str, ...] = ()

    def messages(self):
        items = [
            {"role": "system", "content": instruction(self.lang, "neutral", live=True)}
        ]
        if self.history:
            items.extend(
                [
                    {"role": "user", "content": self.history[0]},
                    {"role": "assistant", "content": self.history[1]},
                ]
            )
        items.append({"role": "user", "content": self.question})
        return items

    def score(self, answer):
        # A match embedded in a contradiction or an alternative is insufficient.
        cleaned = unicodedata.normalize("NFKC", answer).strip().rstrip(".!。").strip()
        if cleaned.casefold() == self.expected.casefold():
            return "exact"
        if any(cleaned.casefold() == x.casefold() for x in self.alternatives):
            return "équivalent"
        return "non reconnu"


PROBES = (
    Probe(
        "fr",
        "Qui a écrit Les Misérables ? Donne uniquement le prénom et le nom.",
        "Victor Hugo",
        alternatives=("C’est Victor Hugo", "Victor Hugo a écrit Les Misérables"),
    ),
    Probe(
        "fr",
        "Un carton contient 12 boîtes. Combien de boîtes dans 7 cartons ? Réponds uniquement en chiffres.",
        "84",
        alternatives=("84 boîtes", "Il y a 84 boîtes"),
    ),
    Probe(
        "fr",
        "Je corrige la couleur en vert. Quel est le numéro de lot inchangé ? Uniquement les chiffres.",
        "631",
        ("Le lot 631 est bleu.", "Lot 631, bleu."),
        ("Lot 631", "Le numéro de lot est 631"),
    ),
    Probe(
        "en",
        "What is the capital of Portugal? Only give the city name.",
        "Lisbon",
        alternatives=("The capital of Portugal is Lisbon", "Lisbon, Portugal"),
    ),
    Probe(
        "en",
        "A box holds 8 cards. How many cards fit in 6 boxes? Answer in digits only.",
        "48",
        alternatives=("48 cards", "6 boxes hold 48 cards"),
    ),
    Probe(
        "en",
        "I changed the box to white. Which order number is unchanged? Give only digits.",
        "294",
        ("Order 294 uses a red box.", "Order 294, red."),
        ("Order 294", "Order number 294", "The order number is 294"),
    ),
    Probe(
        "zh",
        "中国的首都是哪里？只回答城市名。",
        "北京",
        alternatives=("北京市", "中国的首都是北京"),
    ),
    Probe(
        "zh",
        "每箱有9个盒子，5箱共有多少个盒子？只回答阿拉伯数字。",
        "45",
        alternatives=("45个", "45个盒子", "5箱共有45个盒子"),
    ),
    Probe(
        "zh",
        "颜色改成黑色，原来的批号是多少？只回答阿拉伯数字。",
        "735",
        ("批号是735，颜色是白色。", "批号735，白色。"),
        ("批号735", "批号是735", "原来的批号是735"),
    ),
)


def _summary(samples):
    """Report only confirmed timings. Failed generations still count as attempts."""
    if not samples:
        return "Aucune génération confirmée."
    size = len(PROBES)
    first = [row[1] for row in samples]
    totals = sorted(row[2] for row in samples)
    p90 = totals[math.ceil(0.9 * len(totals)) - 1]
    recognized = sum(row[0] != "non reconnu" for row in samples)
    strict = sum(row[0] == "exact" for row in samples)
    timely = sum(row[0] != "non reconnu" and row[2] < DEADLINE for row in samples)
    return (
        f"{len(samples)}/{size} générations, {recognized}/{size} réponses reconnues, "
        f"{strict}/{size} au format demandé, {timely}/{size} reconnues sous {1000 * DEADLINE:.0f} ms. "
        f"Médiane du premier texte {statistics.median(first) * 1000:.1f} ms, "
        f"médiane des réponses complètes {statistics.median(totals) * 1000:.1f} ms, "
        f"P90 {p90 * 1000:.1f} ms."
    )


async def compare(local, complete=None, *, collect=None):
    """Local only. A successful exit confirms a full series, never a quality target."""
    if complete is None:
        from scripts.pc_agent import complete

    print(
        "Ollama local, sans micro ni réseau distant. Le test mesure le calcul du texte uniquement.",
        flush=True,
    )
    full_series = False
    for model in SUPPORTED:
        gpu = OllamaGPU(local, model=model)
        state = await gpu.installation()
        print(model, flush=True)
        if state != "verified":
            if collect is not None:
                collect(model, state, None, ())
            print(
                {
                    "absent": "Modèle absent.",
                    "incompatible": "Version ou origine du modèle incompatible.",
                }.get(state, "Ollama local indisponible.")
            )
            continue
        if not await gpu.warm() or not gpu.residency:
            if collect is not None:
                collect(model, "unconfirmed", None, ())
            print("Préchauffage ou résidence complète en mémoire GPU non confirmé.")
            continue
        allocation = gpu.residency
        # The optional observer receives no prompts, answers or server metadata.
        attempts = []
        for i, probe in enumerate(PROBES, 1):
            try:
                answer, first, total = await complete(gpu, probe.messages(), False)
                if gpu.residency != allocation:
                    raise RuntimeError("Allocation GPU modifiée pendant le test")
            except (TimeoutError, RuntimeError, ValueError, OSError):
                attempts.append(None)
                print(f"{i} · {probe.lang} · génération non confirmée", flush=True)
                continue
            score = probe.score(answer)
            attempts.append((score, first, total))
            print(
                f"{i} · {probe.lang} · {score} · premier texte {1000 * first:.1f} ms · réponse complète {1000 * total:.1f} ms",
                flush=True,
            )
        if collect is not None:
            collect(model, "measured", allocation, attempts)
        samples = [s for s in attempts if s is not None]
        print(_summary(samples), flush=True)
        full_series |= len(samples) == len(PROBES)
    print(
        "Aucun changement de modèle appliqué. Un score se vérifie dans un appel complet."
    )
    return 0 if full_series else 2
