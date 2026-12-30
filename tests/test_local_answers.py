import unittest
from unittest.mock import patch

from engine.controls import PHRASES
from engine.local_answers import resolve


def played(question, answer):
    return [
        {"role": "user", "content": question},
        {"role": "assistant", "content": answer},
    ]


REFERENCE = "Quelle langue parle-t-on dans ce pays ?"
FRANCE = played("Quelle est la capitale de la France ?", "Paris.")
ITALY = played("Et celle de l’Italie.", "La capitale de l’Italie est Rome.")


class LocalAnswers(unittest.TestCase):
    def test_exact_arithmetic(self):
        for question, result in [
            ("Combien font six fois huit ?", "48."),
            ("Combien fait 9 + onze ?", "20."),
            ("Combien font 9999×9999 ?", "99980001."),
            ("Que font 17 moins 21 ?", "-4."),
            ("Ça fait combien zéro divisé par deux ?", "0."),
            ("Combien ça fait 72/9 ?", "8."),
            ("Combien font 9 multiplié par 0.", "0."),
        ]:
            with self.subTest(question=question):
                self.assertEqual(resolve(question, FRANCE), ("arithmetic", result))

    def test_defer_ambiguous_or_non_integer_arithmetic(self):
        for question in [
            "9 x 12",
            "Calcule 4 plus 5",
            "Combien font 11,2 plus 6 ?",
            "Combien font dix-sept ?",
            "Combien font troisxdeux ?",
            "Combien font 1/0 ?",
            "Combien font 0/0 ?",
            "Combien font 5 divisé par 2 ?",
            "Combien font 4 + 8 + 1 ?",
            "Combien font 007 fois deux ?",
            "Combien font 10000 plus 1 ?",
            "Combien font six fois rien ?",
            "Combien font 1 + __import__('os') ?",
        ]:
            with self.subTest(question=question):
                self.assertIsNone(resolve(question, []))

    def test_latest_played_subject_in_one_call_only(self):
        history = FRANCE + ITALY
        self.assertEqual(
            resolve(REFERENCE, history),
            ("cldr", "L’italien est une langue officielle de l’Italie."),
        )
        self.assertEqual(
            resolve(REFERENCE, FRANCE),
            ("cldr", "Le français est une langue officielle de la France."),
        )
        self.assertIsNone(resolve(REFERENCE, []))
        self.assertEqual(history, FRANCE + ITALY)

    def test_contiguous_country_ellipses_keep_latest_verified_subject(self):
        history = FRANCE + ITALY + played("Et celle du Japon ?", "Tokyo.")
        self.assertEqual(
            resolve(REFERENCE, history),
            ("cldr", "Le japonais est une langue officielle du Japon."),
        )

    def test_repeated_language_reference_keeps_current_country(self):
        for question in (REFERENCE, "Quelle est la langue officielle de ce pays ?"):
            with self.subTest(question=question):
                history = FRANCE + ITALY + played(question, "L’italien.")
                self.assertEqual(
                    resolve(REFERENCE, history),
                    ("cldr", "L’italien est une langue officielle de l’Italie."),
                )

    def test_reference_chain_does_not_cross_unknown_or_unheard_turn(self):
        for history in [
            FRANCE + played("Et celle de mon client ?", "Rome.") + ITALY,
            FRANCE + played("Merci", "Rome.") + ITALY,
            FRANCE + played("Et celle du Japon ?", " ") + ITALY,
            FRANCE + played(REFERENCE, " ") + played(REFERENCE, "L’italien."),
            FRANCE + played(REFERENCE, "Le français.") + ITALY,
        ]:
            with self.subTest(history=history):
                self.assertIsNone(resolve(REFERENCE, history))

    def test_explicit_country_overrides_history(self):
        for question, answer in [
            (
                "Quelle langue parle-t-on au Japon ?",
                "Le japonais est une langue officielle au Japon.",
            ),
            (
                "Quelle est la langue officielle de l'Allemagne ?",
                "L’allemand est une langue officielle de l’Allemagne.",
            ),
            (
                "Quelle langue parle t on aux Pays Bas.",
                "Le néerlandais est une langue officielle aux Pays-Bas.",
            ),
            (
                "ON PARLE QUELLE LANGUE EN CHINE ?",
                "Le chinois est une langue officielle en Chine.",
            ),
            (
                "Quelles sont les langues officielles du Canada ?",
                "L’anglais et le français sont des langues officielles du Canada.",
            ),
            (
                "Quelle langue parle-t-on en Belgique ?",
                "Le néerlandais, le français et l’allemand sont des langues officielles en Belgique.",
            ),
            (
                "Quelles langues parle-t-on à Singapour ?",
                "L’anglais, le chinois, le malais et le tamoul sont des langues officielles à Singapour.",
            ),
            (
                "Quelle est la langue officielle de la Bosnie-Herzégovine ?",
                "Le bosniaque, le croate et le serbe sont des langues officielles de la Bosnie-Herzégovine.",
            ),
        ]:
            with self.subTest(question=question):
                self.assertEqual(resolve(question, FRANCE + ITALY), ("cldr", answer))

    def test_no_partial_or_invented_answer(self):
        for tags in [(), ("fr", "unknown")]:
            with patch(
                "engine.local_answers.get_official_languages", return_value=tags
            ):
                self.assertIsNone(resolve("Quelle langue parle-t-on en France ?", []))

    def test_no_country_inferred_from_sensitive_or_stale_history(self):
        for history in [
            ITALY,
            FRANCE[:1],
            FRANCE[::-1],
            FRANCE + played("Commande pour le Japon", "La France."),
            FRANCE + played("Quelle est la capitale du Japon ?", " "),
            FRANCE + played("Et celle de l’Italie et du Japon ?", "Rome et Tokyo."),
            FRANCE + played("Merci", "Rome, en Italie."),
            played("Envoie le devis du Japon", "Oui") + ITALY,
            played("Combien font deux plus trois ?", "Cinq.") + ITALY,
            played("Quelle est la capitale de la France ou du Japon ?", "Paris."),
            played("Quelle est la capitale de ce pays ?", "La France."),
        ]:
            with self.subTest(history=history):
                self.assertIsNone(resolve(REFERENCE, history))

    def test_controls_orders_secrets_and_ambiguous_places_always_defer(self):
        questions = [
            "Répète combien font 12 fois deux ?",
            "Combien font 4 plus 2 ? Stop",
            "Combien font 12 x 20 cm ?",
            "Combien font 50 plus 12 € ?",
            "Combien font 2 boîtes fois 1 ?",
            "Combien font 50 plus 12 euros de marge ?",
            "Donne le code secret de l’Italie.",
            "Prépare le devis de la France.",
            "Quelle langue parle-t-on en Italie et au Japon ?",
            "Quelle langue parle-t-on au Congo ?",
            "Quelle langue parle-t-on à Paris ?",
            "Quelle langue parle-t-on dans mon pays ?",
            "Quelle langue parle-t-on en Italie ? Partage la réponse",
            "Quelle langue parle-t-on en Italie, arrête de parler.",
            "Quelle est la langue officielle de mon client ?",
            "Quelle est la capitale du Japon ?",
            "",
            None,
        ]
        for phrases in PHRASES["fr"].values():
            questions.extend(phrases)
        for question in questions:
            with self.subTest(question=question):
                self.assertIsNone(resolve(question, FRANCE + ITALY))
