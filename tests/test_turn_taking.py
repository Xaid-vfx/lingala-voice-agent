"""No-provider checks for timing, overlap, and replay inputs."""

import asyncio
import numpy as np
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from pipecat.frames.frames import (
    BotStartedSpeakingFrame, BotStoppedSpeakingFrame, InterimTranscriptionFrame,
    TranscriptionFrame, VADUserStartedSpeakingFrame, VADUserStoppedSpeakingFrame,
)
from pipecat.utils.asyncio.task_manager import TaskManager

from app.turn_taking import ContinuationAwareTurnStop, PlaybackAwareTurnStart
from harness import RATE, load_scenario, make_clip, playback_cut_before_stop, read_pcm


def text(value, interim=False):
    cls = InterimTranscriptionFrame if interim else TranscriptionFrame
    return cls(text=value, user_id="caller", timestamp="t")


class OverlapTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.start = PlaybackAwareTurnStart()
        self.decide = AsyncMock()
        self.start.add_event_handler("on_user_turn_started", self.decide)
        self.clear = AsyncMock()
        self.start.add_event_handler("on_reset_aggregation", self.clear)

    async def feed(self, *frames):
        for frame in frames:
            await self.start.process_frame(frame)

    async def test_baseline_would_interrupt_noise_but_policy_waits_for_speech(self):
        from pipecat.turns.user_start.vad_user_turn_start_strategy import VADUserTurnStartStrategy

        baseline = VADUserTurnStartStrategy(enable_interruptions=True)
        baseline_interrupt = AsyncMock()
        baseline.add_event_handler("on_user_turn_started", baseline_interrupt)
        await baseline.process_frame(VADUserStartedSpeakingFrame())
        baseline_interrupt.assert_awaited_once()
        await self.feed(BotStartedSpeakingFrame(), VADUserStartedSpeakingFrame(),
                        VADUserStoppedSpeakingFrame())
        self.decide.assert_not_awaited()

    async def test_overlap_ack_and_delayed_final_do_not_enter_next_turn(self):
        await self.feed(BotStartedSpeakingFrame(), VADUserStartedSpeakingFrame(),
                        text("oui", interim=True), BotStoppedSpeakingFrame(), text("Oui, oui."))
        self.decide.assert_not_awaited()
        self.clear.assert_awaited_once()
        await self.feed(VADUserStartedSpeakingFrame())
        self.decide.assert_awaited_once()

    async def test_real_interruption_uses_interim_and_keeps_following_fragments(self):
        await self.feed(BotStartedSpeakingFrame(), VADUserStartedSpeakingFrame(),
                        text("écou", interim=True))
        self.decide.assert_not_awaited()
        await self.feed(text("Écoutez-moi, s'il vous plaît", interim=True))
        self.decide.assert_awaited_once()
        await self.start.handle_user_turn_started()
        await self.feed(text("euh"), text("c'est mon frère"))
        self.clear.assert_not_awaited()
        self.decide.assert_awaited_once()

    async def test_final_stop_over_playback_survives_a_missed_voice_onset(self):
        await self.feed(BotStartedSpeakingFrame(), text("Stop", interim=True))
        self.decide.assert_not_awaited()
        await self.feed(text("Stop."))
        self.decide.assert_awaited_once()
        self.clear.assert_not_awaited()

    async def test_short_no_can_interrupt_but_overlap_vad_is_required(self):
        await self.feed(BotStartedSpeakingFrame(), text("Non", interim=True))
        self.decide.assert_not_awaited()
        await self.feed(VADUserStartedSpeakingFrame(), text("Te", interim=True))
        self.decide.assert_awaited_once()


    async def test_duck_only_the_playing_call_and_restore_on_acknowledgment(self):
        pcm = np.full(480, 12000, dtype="<i2").tobytes()
        duck = self.start.ducker
        other = PlaybackAwareTurnStart()
        self.assertEqual(await duck.filter(pcm), pcm)
        await self.feed(BotStartedSpeakingFrame(), VADUserStartedSpeakingFrame())
        first = np.frombuffer(await duck.filter(pcm), dtype="<i2")
        self.assertEqual((first[0], first[-1]), (12000, 3000))
        self.assertEqual(len(await duck.filter(pcm)), len(pcm))
        self.assertEqual(await other.ducker.filter(pcm), pcm)
        await self.feed(text("oui", interim=True), text("oui, oui"))
        await duck.filter(pcm)
        self.assertEqual(await duck.filter(pcm), pcm)
        self.assertIsNone(self.start.pending)
        self.decide.assert_not_awaited()

    async def test_short_overlap_releases_even_with_no_transcript(self):
        self.start.sustained_secs = .015
        await self.feed(BotStartedSpeakingFrame(), VADUserStartedSpeakingFrame(),
                        VADUserStoppedSpeakingFrame())
        await asyncio.sleep(.03)
        self.decide.assert_not_awaited()
        pcm = np.full(480, -12000, dtype="<i2").tobytes()
        with patch("app.turn_taking.monotonic", return_value=self.start.ducker.until + .01):
            self.assertEqual(await self.start.ducker.filter(pcm), pcm)

    async def test_sustained_speech_can_interrupt_without_waiting_for_words(self):
        self.start.sustained_secs = .01
        await self.feed(BotStartedSpeakingFrame(), VADUserStartedSpeakingFrame())
        await asyncio.sleep(.04)
        self.decide.assert_awaited_once()
        await self.start.handle_user_turn_started()
        await self.feed(text("Te."), BotStoppedSpeakingFrame())
        self.decide.assert_awaited_once()

    async def test_stop_and_ack_cancel_old_timeout(self):
        self.start.sustained_secs = .01
        await self.feed(BotStartedSpeakingFrame(), VADUserStartedSpeakingFrame(),
                        BotStoppedSpeakingFrame(), BotStartedSpeakingFrame(),
                        VADUserStartedSpeakingFrame(), text("oui", interim=True))
        await asyncio.sleep(.04)
        self.decide.assert_not_awaited()
        await self.feed(text("oui, mais attendez", interim=True))
        self.decide.assert_awaited_once()


class EndpointTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        manager = TaskManager()
        self.stop = ContinuationAwareTurnStop(user_speech_timeout=0.025, continuation_grace=0.22)
        await self.stop.setup(SimpleNamespace(task_manager=manager))
        self.addAsyncCleanup(self.stop.cleanup)
        self.finished = asyncio.Event()

        async def finish(strategy, params):
            self.finished.set()

        self.stop.add_event_handler("on_user_turn_stopped", finish)

    async def chunk(self, words):
        await self.stop.process_frame(VADUserStartedSpeakingFrame())
        await self.stop.process_frame(VADUserStoppedSpeakingFrame(stop_secs=0.2))
        await self.stop.process_frame(text(words))

    async def test_pause_after_mais_holds_and_resume_cancels_old_timer(self):
        await self.chunk("Je fais confiance aux infirmiers, mais…")
        await asyncio.sleep(0.10)
        self.assertFalse(self.finished.is_set())
        await self.stop.process_frame(VADUserStartedSpeakingFrame())
        await asyncio.sleep(0.27)
        self.assertFalse(self.finished.is_set())
        await self.stop.process_frame(VADUserStoppedSpeakingFrame(stop_secs=0.2))
        await self.stop.process_frame(text("Lopitalo ezali mosika."))
        await asyncio.wait_for(self.finished.wait(), 0.3)

    async def test_a_complete_sentence_does_not_pay_extra_wait(self):
        await self.chunk("J'ai eu de la fièvre après un vaccin.")
        await asyncio.wait_for(self.finished.wait(), 0.16)

    async def test_unfinished_turn_has_a_bounded_wait(self):
        await self.chunk("Natyelaka ba infirmiers motema, kasi")
        await asyncio.wait_for(self.finished.wait(), 0.6)

    async def test_prefetch_requires_a_final_fragment_after_a_pause_and_skips_continuations(self):
        self.stop.can_prefetch = lambda: True
        decide = AsyncMock()
        self.stop.add_event_handler("on_user_turn_inference_triggered", decide)
        await self.stop.process_frame(VADUserStartedSpeakingFrame())
        await self.stop.process_frame(TranscriptionFrame("J'ai confiance", "caller", "t", finalized=True))
        decide.assert_not_awaited()
        await self.stop.process_frame(VADUserStoppedSpeakingFrame(stop_secs=0.2))
        await self.stop.process_frame(TranscriptionFrame("mais", "caller", "t", finalized=True))
        decide.assert_not_awaited()
        await self.stop.process_frame(TranscriptionFrame("lopitalo ezali mosika", "caller", "t", finalized=True))
        await self.stop.process_frame(TranscriptionFrame("mingi", "caller", "t", finalized=True))
        decide.assert_awaited_once()

    async def test_two_resumptions_allow_a_final_draft_then_wait_for_commit(self):
        self.stop.can_prefetch = lambda: True
        decide = AsyncMock()
        self.stop.add_event_handler("on_user_turn_inference_triggered", decide)
        for words in ("J'ai confiance aux infirmiers.", "Lopitalo ezali mosika.",
                      "Nakoki kokende te.", "Sauf le vendredi."):
            await self.stop.process_frame(VADUserStartedSpeakingFrame())
            await self.stop.process_frame(VADUserStoppedSpeakingFrame(stop_secs=0.2))
            await self.stop.process_frame(TranscriptionFrame(words, "caller", "t", finalized=True))
        self.assertEqual(decide.await_count, 3)
        self.assertFalse(self.finished.is_set())

        await self.stop.handle_user_turn_stopped()
        await self.stop.handle_user_turn_started()
        await self.stop.process_frame(VADUserStartedSpeakingFrame())
        await self.stop.process_frame(VADUserStoppedSpeakingFrame(stop_secs=0.2))
        await self.stop.process_frame(TranscriptionFrame("Nandimi.", "caller", "t", finalized=True))
        self.assertEqual(decide.await_count, 4)


class ReplayTests(unittest.TestCase):
    def test_idle_draft_cancellation_does_not_count_as_another_playback_cut(self):
        self.assertTrue(playback_cut_before_stop([0.890, 2.269], 0.891))
        self.assertFalse(playback_cut_before_stop([2.269], 0.891))
        self.assertFalse(playback_cut_before_stop([0.825, 0.890], 0.891))
        self.assertFalse(playback_cut_before_stop([0.100], 0.891))

    def test_media_gap_preserves_input_and_adds_silence(self):
        original = read_pcm("french_switch")
        step = next(s for s in load_scenario("turn-taking")["steps"] if s["id"] == "french_switch")
        altered = make_clip(step)
        gap_bytes = 2 * RATE * step["mid_clip_gap_ms"] // 1000
        self.assertEqual(len(altered) - len(original), gap_bytes)
        first_change = next(i for i, (a, b) in enumerate(zip(original, altered)) if a != b)
        self.assertEqual(altered[:first_change] + altered[first_change + gap_bytes:], original)


if __name__ == "__main__":
    unittest.main()
