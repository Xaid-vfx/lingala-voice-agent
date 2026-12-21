"""Turn strategies for a multilingual interview over the cascaded pipeline."""

import asyncio
from time import monotonic

import numpy as np
from pipecat.audio.filters.base_audio_filter import BaseAudioFilter

from pipecat.frames.frames import (
    BotStartedSpeakingFrame, BotStoppedSpeakingFrame, InterimTranscriptionFrame,
    TranscriptionFrame, VADUserStartedSpeakingFrame, VADUserStoppedSpeakingFrame,
)
from pipecat.turns.types import UserTurnSpeculation
from pipecat.turns.user_start.base_user_turn_start_strategy import BaseUserTurnStartStrategy
from pipecat.turns.user_stop.speech_timeout_user_turn_stop_strategy import SpeechTimeoutUserTurnStopStrategy

from app.interview import normalize, stop_requested


BACKCHANNEL = frozenset({"ah", "aha", "euh", "eh", "ee", "hm", "hum", "hmm", "mhm",
                         "mm", "uh", "um", "oui", "ouais", "yes", "yeah", "iyo", "ok",
                         "okay", "daccord", "d", "accord", "cough", "noise", "laughter"})
SHORT_INTERRUPTS = frozenset({"no", "non", "te", "stop", "wait", "attends", "zela"})
CONTINUATIONS = ("but", "and", "because", "mais", "et", "parce que", "kasi", "mpe", "mpo ete")


def is_barge_in(text, *, final):
    words = normalize(text).split()
    if not words or all(word in BACKCHANNEL for word in words):
        return False
    if any(word in SHORT_INTERRUPTS for word in words):
        return True
    # Wait for a second lexical word in an interim, which can be an unfinished
    # hypothesis. A finalized single word may be a valid answer or correction.
    return final or sum(word not in BACKCHANNEL for word in words) >= 2


class PlaybackDucker(BaseAudioFilter):
    """Lower outgoing PCM at playout, without clearing Pipecat's queued speech."""

    def __init__(self):
        self.until = 0.0
        self.gain = 1.0

    async def start(self, sample_rate):
        self.gain = 1.0
        self.until = 0.0

    async def stop(self):
        self.until = 0.0

    async def process_frame(self, frame):
        pass  # No external controls. Only this call's turn strategy changes gain.

    def duck(self):
        # A lost stop frame must never leave the rest of the call attenuated.
        self.until = monotonic() + 1.2

    def release(self, delay=0.0):
        self.until = min(self.until, monotonic() + delay)

    async def filter(self, audio):
        target = 0.25 if monotonic() < self.until else 1.0
        if target == self.gain == 1.0 or not audio:
            return audio
        samples = np.frombuffer(audio, dtype="<i2")
        # Ramp over one transport block to avoid clicks.
        gain = np.linspace(self.gain, target, samples.size, dtype=np.float32)
        self.gain = target
        return (samples * gain).astype("<i2").tobytes()


class PlaybackAwareTurnStart(BaseUserTurnStartStrategy):
    """Duck on overlap. Cut on words or sustained, uninterrupted speech."""

    def __init__(self, ducker=None, *, sustained_secs=0.55):
        super().__init__(enable_interruptions=True)
        self.ducker = ducker or PlaybackDucker()
        self.sustained_secs = sustained_secs
        self.playing = False
        self.active_turn = False
        self.overlap = False
        self.pending = None

    @property
    def requires_vad(self):
        return True

    def cancel_pending(self):
        if self.pending is not None:
            self.pending.cancel()
            self.pending = None

    async def sustained_overlap(self):
        await asyncio.sleep(self.sustained_secs)
        self.pending = None
        if self.playing and self.overlap and not self.active_turn:
            await self.report_user_turn_started()

    async def cleanup(self):
        task = self.pending
        self.cancel_pending()
        if task:
            await asyncio.gather(task, return_exceptions=True)
        await super().cleanup()

    async def handle_user_turn_started(self):
        self.cancel_pending()
        self.active_turn = True
        self.overlap = False

    async def handle_user_turn_stopped(self):
        self.active_turn = False

    async def process_frame(self, frame):
        if isinstance(frame, BotStartedSpeakingFrame):
            self.playing = True
            return
        if isinstance(frame, BotStoppedSpeakingFrame):
            self.playing = False
            self.cancel_pending()
            self.ducker.release()
            return
        if self.active_turn:
            return
        if isinstance(frame, VADUserStartedSpeakingFrame):
            self.cancel_pending()
            self.overlap = self.playing
            if self.overlap:
                self.ducker.duck()
                self.pending = asyncio.create_task(self.sustained_overlap())
            else:
                await self.report_user_turn_started()
            return
        if isinstance(frame, VADUserStoppedSpeakingFrame):
            self.cancel_pending()
            # Keep the lexical gate open for a late transcript. Allow a short
            # gap between words without pulsing the volume back to full.
            self.ducker.release(0.20)
            return
        if not isinstance(frame, (InterimTranscriptionFrame, TranscriptionFrame)):
            return
        final = isinstance(frame, TranscriptionFrame)
        # A quiet, finalized request to leave must survive a missed VAD onset.
        if final and stop_requested(frame.text):
            self.cancel_pending()
            await self.report_user_turn_started()
            return
        if self.overlap:
            if is_barge_in(frame.text, final=final):
                self.cancel_pending()
                await self.report_user_turn_started()
                return
            words = normalize(frame.text).split()
            if words and all(w in BACKCHANNEL for w in words):
                self.cancel_pending()
                self.ducker.release()
            if final:
                # Pipecat's user aggregator sees final text before the strategy.
                # Remove a rejected overlap before the next real caller turn.
                await self.trigger_reset_aggregation()
        elif self.playing:
            if final:
                await self.trigger_reset_aggregation()
        elif final and normalize(frame.text):
            # A provider can sometimes finalize speech below Silero's threshold.
            await self.report_user_turn_started()


class ContinuationAwareTurnStop(SpeechTimeoutUserTurnStopStrategy):
    """Keep Pipecat's normal speech/STT waits, adding time for clear continuations."""

    # Two mid-answer pauses can each consume a draft. Give the final
    # fragment a chance to overlap the existing wait, with a per-turn cap.
    MAX_DRAFTS = 3

    def __init__(self, *, user_speech_timeout, continuation_grace, can_prefetch=None):
        super().__init__(user_speech_timeout=user_speech_timeout)
        self.grace = continuation_grace
        self.tail = ""
        self.hold = None
        self.can_prefetch = can_prefetch
        self.paused = False
        self.drafted_in_pause = False
        self.draft_count = 0

    def cancel_hold(self):
        if self.hold is not None:
            self.hold.cancel()
            self.hold = None

    async def handle_user_turn_started(self):
        self.tail = ""
        self.cancel_hold()
        self.paused = False
        self.drafted_in_pause = False
        self.draft_count = 0
        await super().handle_user_turn_started()

    async def handle_user_turn_stopped(self):
        self.tail = ""
        self.cancel_hold()
        self.paused = False
        self.drafted_in_pause = False
        self.draft_count = 0
        await super().handle_user_turn_stopped()

    async def cleanup(self):
        task = self.hold
        self.cancel_hold()
        if task:
            await asyncio.gather(task, return_exceptions=True)
        await super().cleanup()

    async def process_frame(self, frame):
        if isinstance(frame, VADUserStartedSpeakingFrame):
            self.tail = ""
            self.cancel_hold()
            self.paused = False
            # Pipecat withdraws the earlier draft when speech resumes.
            # Allow at most one new request per later pause.
            self.drafted_in_pause = False
        elif isinstance(frame, VADUserStoppedSpeakingFrame):
            self.paused = True
        elif isinstance(frame, TranscriptionFrame) and frame.text.strip():
            self.tail = normalize(frame.text)
            if (frame.finalized and self.paused and not self.drafted_in_pause
                    and self.draft_count < self.MAX_DRAFTS and not self.is_continuation()
                    and self.can_prefetch and self.can_prefetch()):
                self.drafted_in_pause = True
                self.draft_count += 1
                # These finalized words are already in the aggregator's current
                # turn buffer. An empty prediction avoids appending them twice.
                await self.start_user_turn_speculation(UserTurnSpeculation(text=""))
        await super().process_frame(frame)

    def is_continuation(self):
        return any(f" {self.tail}".endswith(f" {word}") for word in CONTINUATIONS)

    async def report_user_turn_stopped(self, **kwargs):
        if self.grace and self.is_continuation():
            if self.hold is None:
                self.hold = asyncio.create_task(self.finish_after_grace(kwargs))
            return
        self.cancel_hold()
        await super().report_user_turn_stopped(**kwargs)

    async def finish_after_grace(self, kwargs):
        await asyncio.sleep(self.grace)
        self.hold = None
        await super().report_user_turn_stopped(**kwargs)
