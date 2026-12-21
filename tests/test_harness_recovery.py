"""Offline failures at the WebRTC client and STT reconnect boundary."""

import json
import time
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from app.bot import report_stt_reconnections
from harness import CallHarness


class FixtureRecoveryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        h = self.h = CallHarness.__new__(CallHarness)
        h.started = time.monotonic() - 12
        h.events = []
        h.args = SimpleNamespace(timeout=0.08)
        h.pc = SimpleNamespace(connectionState="connected")
        h.caller = SimpleNamespace(say=AsyncMock())
        h.speaking = False
        h.transition_events = [{"to": "interview"}]
        self.step = {"id": "unseen", "english": "I need more time."}
        self.timing = {"caller_start_seconds": 1, "caller_end_seconds": 9}

    def reconnect(self):
        self.h.message(json.dumps({"type": "server-message", "data": {"kind": "stt-reconnected"}}))

    def commit(self, *_):
        self.h.stamp("user-transcription", data={"text": "Il me faut du temps.", "final": True})

    async def check(self):
        return await self.h.wait_for_transcript(self.step, b"saved audio", self.timing)

    async def test_only_successful_reconnection_is_announced(self):
        stt = Mock()
        handlers = {}
        stt.event_handler.side_effect = lambda key: lambda handler: handlers.update({key: handler})
        log = SimpleNamespace(write=Mock(), publish=AsyncMock())
        report_stt_reconnections(stt, log)
        await handlers["on_connected"](stt)
        log.publish.assert_not_awaited()
        await handlers["on_connected"](stt)
        log.publish.assert_awaited_once_with("stt-reconnected")

    async def test_nonfatal_error_does_not_poison_later_waits(self):
        self.h.message(json.dumps({"type": "error", "data": {"fatal": False}}))
        self.commit()
        self.assertEqual(await self.check(), (1, 9))
        await self.h.wait(lambda: True, "later playback")
        self.h.caller.say.assert_not_awaited()

    async def test_missing_transcript_repeats_pcm_once_after_reconnect(self):
        self.h.stamp("error", data={"fatal": False})
        self.reconnect()
        self.h.caller.say.side_effect = self.commit
        with patch("harness.asyncio.sleep", new_callable=AsyncMock):
            marker, end = await self.check()
        self.h.caller.say.assert_awaited_once_with(b"saved audio")
        self.assertEqual(marker, self.timing["retry_start_seconds"])
        self.assertEqual(end, self.timing["retry_end_seconds"])
        self.assertEqual(self.timing["caller_end_seconds"], 9)
        self.assertTrue(self.h.after(1, "fixture-start")[0]["retry"])

    async def test_late_commit_prevents_duplicate_answer(self):
        self.reconnect()
        with patch("harness.asyncio.sleep", new=AsyncMock(side_effect=self.commit)):
            self.assertEqual(await self.check(), (1, 9))
        self.h.caller.say.assert_not_awaited()

    async def test_no_blind_retry_on_timeout_or_missing_audio(self):
        self.h.stamp("error", data={"fatal": False})
        with self.assertRaises(TimeoutError):
            await self.check()
        self.h.caller.say.assert_not_awaited()

    async def test_fatal_or_unclassified_errors_still_abort(self):
        for data in ({"fatal": True}, {}):
            self.h.events.clear()
            self.h.stamp("error", data=data)
            self.commit()
            with self.assertRaisesRegex(RuntimeError, "fatal"):
                await self.check()
        self.h.caller.say.assert_not_awaited()

    async def test_no_replay_after_agent_reply_or_during_protected_turns(self):
        with patch("harness.asyncio.sleep", new_callable=AsyncMock):
            for stage, interrupt in (("consent", False), ("eligibility", False),
                                     ("closing", False), ("interview", True)):
                self.h.transition_events = [{"to": stage}]
                self.step["interrupt"] = interrupt
                self.reconnect()
                with self.assertRaisesRegex(RuntimeError, "protected"):
                    await self.check()
            self.h.stamp("bot-started-speaking")
            with self.assertRaisesRegex(RuntimeError, "spoke"):
                await self.check()
        self.h.caller.say.assert_not_awaited()

    async def test_second_drop_does_not_repeat_forever(self):
        self.reconnect()
        self.h.caller.say.side_effect = lambda *_: self.reconnect()
        with patch("harness.asyncio.sleep", new_callable=AsyncMock):
            with self.assertRaisesRegex(RuntimeError, "no final"):
                await self.check()
        self.h.caller.say.assert_awaited_once()
