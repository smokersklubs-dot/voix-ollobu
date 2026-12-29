"""Regression: transport coalescing must not delay the first safe spoken clause."""
import unittest

from engine.providers import sentences


async def stream(chunks, *, live=True):
    async def tokens():
        for chunk in chunks:
            yield chunk
    return [part async for part in sentences(
        tokens(), live=live, question="Pourquoi les réactions accélèrent-elles ?"
    )]


class CoalescedClause(unittest.IsolatedAsyncioTestCase):
    async def test_same_clause_when_tokens_arrive_in_one_packet(self):
        initial = "La chaleur accélère les réactions"
        suffix = " parce que les molécules bougent davantage. "
        fragmented = await stream([initial + " parce que ", "les molécules bougent davantage. "])
        coalesced = await stream([initial + suffix])
        self.assertEqual(fragmented[0], initial)
        self.assertEqual(coalesced, fragmented)
        self.assertEqual(" ".join(coalesced), (initial + suffix).strip())

    async def test_preserve_negated_or_quoted_sentence(self):
        for text in (
            "La chaleur ne ralentit pas les réactions parce que les molécules bougent davantage. ",
            'Il a dit "la chaleur accélère les réactions" parce que le document le montre. ',
        ):
            with self.subTest(text=text):
                self.assertEqual(await stream([text]), [text.strip()])

    async def test_non_live_profile_is_unchanged(self):
        text = "La chaleur accélère les réactions parce que les molécules bougent davantage. "
        self.assertEqual(await stream([text], live=False), [text.strip()])

    async def test_earlier_punctuation_wins(self):
        text = "La chaleur accélère les réactions. Les molécules bougent davantage parce que leur énergie augmente. "
        result = await stream([text])
        self.assertEqual(result[0], "La chaleur accélère les réactions.")
        self.assertEqual(" ".join(result), text.strip())
