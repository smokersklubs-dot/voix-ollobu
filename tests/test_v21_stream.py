"""First complete answer and topic continuity on an interrupted call."""

import asyncio
from types import SimpleNamespace
import unittest

from engine.dialogue import Delivery
from engine.providers import sentences, short_answer_end
from engine.session import Session


class Stream(unittest.IsolatedAsyncioTestCase):
    async def test_complete_word_need_not_wait_for_decoder_eof(self):
        resume = asyncio.Event()

        async def chunks():
            yield "  Lis"
            yield "bonne."
            await resume.wait()
            yield " Au Portugal."

        stream = sentences(chunks(), live=True, quick_end=True,
                           question="Quelle est la capitale du Portugal ?")
        self.assertEqual(await asyncio.wait_for(anext(stream), 1), "Lisbonne.")
        resume.set()
        self.assertEqual([s async for s in stream], ["Au Portugal."])

    async def test_preserve_unfinished_stream_failure(self):
        async def chunks():
            yield "Bruxelles."
            raise RuntimeError("interrupted")

        stream = sentences(chunks(), live=True, quick_end=True,
                           question="Et celle de la Belgique ?")
        self.assertEqual(await anext(stream), "Bruxelles.")
        with self.assertRaisesRegex(RuntimeError, "interrupted"):
            await anext(stream)

    def test_no_premature_cut(self):
        question = "Quelle est la valeur approximative ?"
        for fragment in ("", "4.", "12.5.", "U.S.", "Mme.", "Voir www.", "« Lyon.",
                         "Voici https://exemple.", "M. Dupont.", "Texte sans point",
                         "MÉTÉO.", "Prof.", "Environ 65.", "Non, merci.", "...."):
            self.assertFalse(short_answer_end(question, fragment), fragment)
        for query in ("Quelle est son adresse ?", "Quel est le prix ?", "Envoie un texte.",
                      "Quel est le site du musée ?", "Quelle est la version actuelle ?"):
            self.assertFalse(short_answer_end(query, "Exemple."), query)


class Topic(unittest.TestCase):
    def setUp(self):
        call = self.call = Session.__new__(Session)
        call.providers = SimpleNamespace(conversation=True, local_tools=True)
        call.mode, call.host, call.snapshot = "call", None, None
        call.vad = SimpleNamespace(accelerate=True)
        call.history = [{"role": "user", "content": "Quelle est la monnaie du Japon ?"},
                        {"role": "assistant", "content": "Le yen."}]
        call.unclear_topic = True

    def test_topic_restored_only_by_audible_answer(self):
        call = self.call
        self.assertEqual(call.dialogue_history(), [])
        self.assertEqual(call.read_only("Et celle du Pérou ?", "fr")[0], "clarification")
        self.assertEqual(call.read_only("Combien font 2 fois 9 ?", "fr"), ("arithmetic", "18."))
        for played in (False, True):
            call.delivery = Delivery("Quelle est la capitale de la Chine ?")
            call.delivery.seal("Pékin.", 1)
            if played:
                call.delivery.begin(1)
                call.delivery.finish(1)
            call.commit_heard()
            if not played:
                self.assertEqual(call.dialogue_history(), [])
                self.assertEqual(call.history[-1]["content"], "Le yen.")
        self.assertEqual(len(call.dialogue_history()), 2)
        self.assertIn("Pékin", call.dialogue_history()[-1]["content"])
        self.assertFalse(call.unclear_topic)

    def test_legacy_history_unchanged(self):
        self.call.providers.conversation = False
        self.assertEqual(self.call.dialogue_history(), self.call.history)
        self.assertIsNot(self.call.dialogue_history(), self.call.history)


class FollowUpRead(unittest.IsolatedAsyncioTestCase):
    async def prepare(self, quick, *, active=True, unclear=False, country=True, live=False, local=False):
        from engine.providers import Transcript
        call = Session.__new__(Session)
        call.providers = SimpleNamespace(conversation=active)
        call.vad = SimpleNamespace(accelerate=True, speaking=False, voiced=42)
        call.turn = 17
        call.book = call.pc = None
        call.short_reads = False
        if live:
            import asyncio
            call.vad.speaking = True
            call.vad.read_ready = False
            call.prepared = asyncio.current_task()
            call.read_only = lambda *a: local
            self.followups = []
            call.offer_draft = lambda *a, **kw: self.followups.append(kw["followup"])
        else:
            call.prepared = None
        call.unclear_topic = unclear
        call.history = [
            {"role": "user", "content": ("Quelle est la monnaie du Japon ?" if country
                                        else "Quel est le prix de cet objet ?")},
            {"role": "assistant", "content": "Le yen."},
        ]
        reads = []

        async def recognize(data, lang, **hints):
            reads.append(hints)
            if hints:
                return Transcript(quick, lang, {"draft": "qwen-local-v1", "computeMs": 17})
            return Transcript("Autre question.", lang, {"computeMs": 23})

        call.recognize = recognize
        result, _, _ = await call.prepare(17, bytes(64000), "fr")
        if live:
            self.assertFalse(call.vad.read_ready)
        return reads, result

    async def test_live_followup_preserves_longer_pause_even_after_recheck(self):
        for text in ("Et celle de la Suède ?", "Et celle du client ?"):
            for local in (True, False):
                await self.prepare(text, live=True, local=local)
                self.assertEqual(self.followups, [] if local else [True])

    async def test_only_confirmed_country_followup_skips_long_encoder(self):
        q = "Et celle de la Suède ?"
        reads, result = await self.prepare(q)
        self.assertEqual(reads, [{"conversational": True, "reference": True}])
        self.assertEqual(result[0], q)
        for kw in (dict(active=False), dict(unclear=True), dict(country=False)):
            reads, result = await self.prepare(q, **kw)
            self.assertEqual(reads, [{}])
            self.assertEqual(result[0], "Autre question.")

    async def test_no_new_subject_control_or_action_from_a_short_probe(self):
        for text in ("Et celui du Canada ?", "Et celle du client ?", "Stop.",
                     "Lis 10 messages.", "Et celle du Canada et du Maroc ?"):
            reads, result = await self.prepare(text)
            self.assertEqual(reads, [{"conversational": True, "reference": True}, {}])
            self.assertEqual(result[0], "Autre question.")
            self.assertEqual(result.timings["sttComputeMs"], 40)


class SpokenFrench(unittest.TestCase):
    def test_only_plain_french_prose_has_emphasis_and_relative_pronouns_cleaned(self):
        from engine.dialogue import spoken_clause

        line = "Un procédé par which on conserve les **aliments**."
        question = "Explique-moi la réfrigération."
        self.assertEqual(spoken_clause(question, line),
                         "Un procédé par lequel on conserve les aliments.")
        self.assertEqual(spoken_clause(question, "La boîte dans which les objets sont rangés."),
                         "La boîte dans laquelle les objets sont rangés.")
        self.assertEqual(spoken_clause(question, "Une boîte avec which we pack."),
                         "Une boîte avec which we pack.")
        for q in ("Traduis ceci.", "Écris le texte.", "Répète.", "Explique le markdown."):
            self.assertEqual(spoken_clause(q, line), line)
        self.assertEqual(spoken_clause("Donne la formule de l’aire du disque.",
                                       "Aire : r *pi* r."), "Aire : r *pi* r.")
        for text in ("3 * 4 = 12", "3 * x * 4", "a * b * c", "Série A*B", "*Fichier", "« Un procédé par which on… »"):
            self.assertEqual(spoken_clause(question, text), text)

    def test_lead_with_the_generated_term_or_author(self):
        from engine.dialogue import spoken_clause

        for question, reply, expected in (
            ("Quel est le synonyme de rapide ?", "Le synonyme de rapide est vif.", "Vif."),
            ("Quel est le contraire de froid ?", "Le contraire de froid est le chaud.", "Le chaud."),
            ("Quel est le pluriel de journal ?", "Le pluriel de journal est journaux.", "Journaux."),
            ("Qui a peint Guernica ?", "Guernica a été peinte par Pablo Picasso.", "Pablo Picasso."),
            ("qui a écrit les misérables.", "Les *Miserables* ont été écrits par Victor Hugo.",
             "Victor Hugo."),
            ("Qui a composé Carmen ?", "Carmen a été composé par **Georges Bizet**.", "Georges Bizet."),
        ):
            with self.subTest(question=question):
                self.assertEqual(spoken_clause(question, reply), expected)

    def test_never_shorten_other_works_qualified_or_incomplete_answers(self):
        from engine.dialogue import spoken_clause

        question = "Qui a écrit Germinal ?"
        plain = "Germinal a été écrit par Émile Zola."
        for query, reply in (
            (question, "Germinal n’a pas été écrit par Victor Hugo."),
            (question, "Germinal a probablement été écrit par Émile Zola."),
            (question, "Germinal a été écrit par Émile Zola en 1885."),
            (question, "Germinal a été écrit par Émile"),
            (question, "Germinal a été publié par Émile Zola."),
            (question, "Nana a été écrit par Émile Zola."),
            ("Qui a écrit Germinal et pourquoi ?", plain),
            ("Répète qui a écrit Germinal.", plain),
            ("Quel est le contraire de lent ?", "Le contraire de lent est souvent rapide."),
            ("Quel est le synonyme de rapide ?", "Le synonyme de lent est calme."),
            ("Quel est le contraire de froid ?", 'Le contraire de froid est "chaud".'),
        ):
            with self.subTest(query=query, reply=reply):
                self.assertEqual(spoken_clause(query, reply), reply)
