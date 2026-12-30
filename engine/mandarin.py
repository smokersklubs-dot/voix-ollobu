"""Offline tone-aware Mandarin front end for Kokoro v1.0, used by its serial worker."""

from functools import lru_cache
import logging
import re
import tempfile
import warnings


@lru_cache(maxsize=1)
def _frontend():
    import jieba
    from misaki.zh import ZHG2P

    # Jieba caches its public segmentation dictionary. Avoid a shared /tmp cache.
    jieba.setLogLevel(logging.ERROR)
    with tempfile.TemporaryDirectory(prefix="voix-lexicon-") as directory:
        jieba.dt.tmp_dir = directory
        jieba.initialize()
    # Kokoro v1.0 requires the original tone alphabet, not the 1.1 frontend.
    return ZHG2P()


def phonemize(text: str) -> str:
    """Return Kokoro phone tokens, not timestamps. Reject unsupported mixed input."""
    if not isinstance(text, str) or not 1 <= len(text) <= 1000:
        raise ValueError("Texte mandarin invalide")
    text = " ".join(text.split())
    if not re.search(r"[\u4e00-\u9fff0-9]", text) or re.search(r"[A-Za-z]", text):
        raise ValueError("Langue mixte non prise en charge par cette voix")
    try:
        # cn2an can put user-provided numbers in warnings on conversion failure.
        with warnings.catch_warnings():
            warnings.filterwarnings(
                "error", category=UserWarning, module=r"cn2an(\.|$)"
            )
            tokens, _ = _frontend()(text)
    except (AssertionError, KeyError, ValueError, IndexError, UserWarning):
        raise ValueError("Phonétisation mandarine impossible") from None
    if not tokens or len(tokens) > 510 or re.search(r"[\u4e00-\u9fff0-9❓]", tokens):
        raise ValueError("Phonèmes absents, incomplets ou trop longs")
    return tokens
