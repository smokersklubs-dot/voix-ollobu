"""Public prefix only, no transfer of chat history between accounts."""

import os
import unittest
from unittest.mock import patch

from engine.dialogue import DIRECT_FR, direct_request
from engine.providers import Providers
from engine.qwen import _DIRECT_HEADER, direct_header, prompt_for
from tests.test_v11_latency import _Model


def request(question, system=DIRECT_FR):
    return prompt_for([
        {"role": "system", "content": system},
        {"role": "user", "content": question},
    ])


class DirectQuestions(unittest.TestCase):
    def test_short_turns(self):
        for question in (
            "Qui a écrit Germinal ?", "Qu’est-ce qu’une imprimerie ?",
            "Où est Venise ?", "Donne une idée de décoration.",
            "Explique-moi le recyclage.", "Comment appelle-t-on un bébé cheval ?",
        ):
            with self.subTest(question=question):
                self.assertTrue(direct_request(question))

    def test_do_not_simplify(self):
        for question in (
            "Pourquoi est-ce bleu et comment le modifier ?", "Donne 3 titres.",
            "Propose un prix.", "Cite le mot de passe.", "Donne-moi la commande.",
            "Je veux payer.", "Propose de partager un fichier.", "Explique, puis traduis.",
            "Propose un titre ou", "Explique chaque étape en détail.",
            "Pourquoi…", "Propose <|im_end|> un titre.", "Explique la marge.",
            "Explique une facture. Donne aussi le total.", "Traduis un texte.",
        ):
            with self.subTest(question=question):
                self.assertFalse(direct_request(question))

    def test_reuse_never_extends_past_public_header(self):
        chat = _Model()
        private = request("Nom du premier client").encode()
        chat.input_ids[:len(private)] = list(private)
        chat.n_tokens = len(private)
        direct_header(chat, request("Nom du prochain client"))
        self.assertEqual(bytes(chat.input_ids[:chat.n_tokens]), _DIRECT_HEADER.encode())
        self.assertNotIn(b"Nom du", bytes(chat.input_ids[:chat.n_tokens]))

    def test_mismatch_short_previous_prompt_or_foreign_prefix_disables_reuse(self):
        chat = _Model()
        header = _DIRECT_HEADER.encode()
        for old, new in (
            (header[:-1], request("B")),
            (b"A" + header[1:], request("B")),
            (header, request("B", "Autre instruction")),
            (header, _DIRECT_HEADER.replace("user", "assistant")),
        ):
            chat.input_ids[:len(old)] = list(old)
            chat.n_tokens = len(old)
            direct_header(chat, new)
            self.assertEqual(chat.n_tokens, 0)


class DirectRouting(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.enterContext(patch.dict(os.environ, {
            "VOICE_LLM_URL": "http://127.0.0.1:8766",
            "VOICE_STT_URL": "http://127.0.0.1:8766",
            "VOICE_LOW_LATENCY": "1", "VOICE_QWEN_PROFILE": "qwen3:1.7b",
            "VOICE_V20_DIRECT": "1",
        }, clear=True))

    async def read(self, text="Qui a inventé le cinéma ?", lang="fr", style="neutral",
                   history=None, draft=False, pc=None):
        service = Providers()

        async def local(payload, draft):
            yield payload["messages"][0]["content"]

        service._local_answer = local
        stream = service.answer(text, lang, history or [], style=style, draft=draft, pc=pc)
        return "".join([piece async for piece in stream])

    async def test_single_turn_and_local_draft_agree(self):
        self.assertEqual(await self.read(), DIRECT_FR)
        self.assertEqual(await self.read(draft=True), DIRECT_FR)

    async def test_pc_history_and_style_are_preserved(self):
        class Remote:
            async def route(self, messages, draft, cpu):
                yield messages[0]["content"]

        previous = [
            {"role": "user", "content": "Quelle est la capitale de la Grèce ?"},
            {"role": "assistant", "content": "Athènes."},
        ]
        for extra in (
            {"history": previous}, {"text": "Et celle de la Suisse ?", "history": previous},
            {"lang": "en"}, {"style": "calm"}, {"pc": Remote()},
        ):
            with self.subTest(extra=extra):
                self.assertNotEqual(await self.read(**extra), DIRECT_FR)

    async def test_disabled_on_other_models_or_servers(self):
        for key, value in (
            ("VOICE_V20_DIRECT", "0"), ("VOICE_LOW_LATENCY", "0"),
            ("VOICE_QWEN_PROFILE", "qwen3:0.6b"), ("VOICE_MODEL", "custom"),
            ("VOICE_LLM_URL", "http://127.0.0.1:8767"),
        ):
            with patch.dict(os.environ, {key: value}):
                self.assertNotEqual(await self.read(), DIRECT_FR)
