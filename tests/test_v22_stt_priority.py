"""Whisper's native lane must not spend time on obsolete queued previews."""
import asyncio
import threading
import unittest
from unittest.mock import patch

from engine.inference import Models


class PreviewPriority(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.model = Models()
        self.addCleanup(lambda: [p.shutdown() for p in self.model.pools.values()])

    async def wait_count(self, target):
        async with asyncio.timeout(2):
            while self.model.recognitions != target:
                await asyncio.sleep(0)

    async def test_waiting_final_supersedes_preview_before_native_entry(self):
        self.model.limit = asyncio.Semaphore(0)
        tasks = []
        with patch.object(self.model, "decode", return_value={"text": "bonjour", "language": "fr"}) as decode:
            try:
                tasks.append(asyncio.create_task(self.model.recognize(b"preview", "fr", True)))
                await self.wait_count(1)
                tasks.append(asyncio.create_task(self.model.recognize(b"final", "fr", False)))
                await self.wait_count(2)
                self.model.limit.release()
                self.model.limit.release()
                preview, final = await asyncio.wait_for(asyncio.gather(*tasks), 3)
                self.assertTrue(preview["partialSkipped"])
                self.assertEqual(final["text"], "bonjour")
                decode.assert_called_once_with(b"final", "fr", True, False)
            finally:
                for task in tasks:
                    if not task.done():
                        task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)

    async def test_lone_preview_still_runs_normally(self):
        with patch.object(self.model, "decode", return_value={"text": "bonjour", "language": "fr"}) as decode:
            preview = await self.model.recognize(b"preview", "fr", True)
            self.assertEqual(preview["text"], "bonjour")
            decode.assert_called_once_with(b"preview", "fr", True, True)
            self.assertEqual(self.model.recognitions, 0)


    async def test_cancelled_native_job_still_rejects_preview_until_released(self):
        entered, release = asyncio.Event(), threading.Event()
        loop = asyncio.get_running_loop()

        def run(*args, **kwargs):
            loop.call_soon_threadsafe(entered.set)
            if not release.wait(3):
                raise TimeoutError("native test worker not released")
            return {"text": "bonjour", "language": "fr"}

        with patch.object(self.model, "decode", side_effect=run):
            task = asyncio.create_task(self.model.recognize(b"final", "fr", False))
            try:
                await asyncio.wait_for(entered.wait(), 2)
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task
                self.assertTrue((await self.model.recognize(b"preview", "fr", True))["partialSkipped"])
            finally:
                release.set()
            result = await self.model.recognize(b"next", "fr", False)
            self.assertEqual(result["text"], "bonjour")
            self.assertFalse(self.model.stt_active.is_set())
