"""Run from the project root with python -m app.bot -t webrtc."""

import asyncio
import sys
from uuid import uuid4

import aiohttp
from loguru import logger
from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.audio.vad.vad_analyzer import VADParams
from pipecat.frames.frames import (
    BotStartedSpeakingFrame, BotStoppedSpeakingFrame, InterruptionFrame,
    LLMContextUserTurnFrame, LLMFullResponseStartFrame, LLMFullResponseEndFrame, LLMTextFrame,
    TranscriptionFrame, TTSSpeakFrame,
    UserStartedSpeakingFrame,
)
from pipecat.processors.frameworks.rtvi import RTVIServerMessageFrame
from pipecat.observers.base_observer import BaseObserver, FramePushed
from pipecat.observers.user_bot_latency_observer import UserBotLatencyObserver
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.processors.frame_processor import FrameDirection
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair, LLMUserAggregatorParams,
)
from pipecat.runner.run import main
from pipecat.runner.types import SmallWebRTCRunnerArguments
from pipecat.transports.base_transport import TransportParams
from pipecat.transports.smallwebrtc.transport import SmallWebRTCTransport
from pipecat.turns.user_turn_strategies import UserTurnStrategies
from pipecat.workers.runner import WorkerRunner

from app.config import Config
from app.records import save_record, server_sample
from app.interview import normalize_interview_transcript
from app.interview_flow import InterviewFlow
from app.services import build_llm, build_stt, build_translation_client, build_tts
from app.translation import translate, error_code
from app.turn_taking import ContinuationAwareTurnStop, PlaybackAwareTurnStart, PlaybackDucker


class ConversationLog(BaseObserver):
    def __init__(self, cfg: Config):
        super().__init__(observe_every_push=False)
        self.call_id = uuid4().hex[:12]
        self._client = build_translation_client(cfg)
        self._model = cfg.translation_model
        self._fallback_model = cfg.translation_fallback_model
        self._queue = asyncio.Queue(maxsize=16)
        self._translators: list[asyncio.Task] = []
        self._reply: list[str] = []
        self._caller = 0
        self._agent = 0
        self._reply_to = 0
        self._speaking = False
        self._segment = 0
        self.send = None
        self.transcript = []
        self.latency = []
        self.interrupted_after = []
        self._cut = False

    async def publish(self, kind, **data):
        if self.send:
            await self.send([RTVIServerMessageFrame(data={"kind": kind, "call_id": self.call_id, **data})])

    def write(self, label: str, text: str):
        print(f"[call {self.call_id} | {label}] {text}", flush=True)

    def start(self):
        self._translators = [asyncio.create_task(self._translate()) for _ in range(2)]
        self.write("INFO", "English glosses are machine translations and may arrive out of order. "
                   "U labels count caller turns; S labels count STT fragments. "
                   "Agent lines are marked control or generated. Playback is logged separately.")

    def _log_text(self, label: str, text: str, *, source="generated"):
        record = {"label": label, "text": text}
        if label.endswith(" CALLER TURN"):
            record.update(speaker="caller", source="stt", caller_turn=self._caller)
        else:
            record.update(speaker="agent", source=source, reply_to=self._reply_to or None)
        self.transcript.append(record)
        self.write(f"{label} ORIGINAL", text)
        if label.endswith(" CALLER TURN"):
            source = normalize_interview_transcript(text)
            if source != text:
                record["translation_source"] = source
                self.write(f"{label} NORMALIZED WORD BOUNDARIES", source)
        try:
            self._queue.put_nowait(record)
        except asyncio.QueueFull:
            self.write(f"{label} ENGLISH", "Unavailable: translation queue is full; call continues.")

    async def _translate(self):
        while True:
            record = await self._queue.get()
            label, text = record["label"], record["text"]
            try:
                result = await translate(self._client, self._model, record.get("translation_source", text),
                                         lambda note: self.write("TRANSLATION", note),
                                         fallback_model=self._fallback_model)
                english = result.english
                if result.uncertain:
                    english = "[UNCERTAIN] " + english
                record.update(english=english, translation_uncertain=result.uncertain)
                self.write(f"{label} ENGLISH (machine)", english)
                await self.publish("english-gloss", label=label, original=text,
                                   english=english, uncertain=result.uncertain)
            except Exception as error:
                english = f"[Translation unavailable: {error_code(error)}]"
                record.update(english=english, translation_uncertain=True)
                self.write(f"{label} ENGLISH", english + "; call continues.")
                await self.publish("english-gloss", label=label, original=text,
                                   english=english, uncertain=True)
            finally:
                self._queue.task_done()

    async def close(self, flow):
        self._flush_reply("generation incomplete at call end")
        try:
            await asyncio.wait_for(self._queue.join(), timeout=24)
        except TimeoutError:
            self.write("INFO", "Pending English translations canceled at call end.")
        finally:
            for task in self._translators:
                task.cancel()
            await asyncio.gather(*self._translators, return_exceptions=True)
            try:
                if flow.stage is not None:
                    await save_record(flow, self._client)
            finally:
                await self._client.aio.aclose()
                self._client.close()
            self.write("INFO", "Call ended.")

    async def on_push_frame(self, data: FramePushed):
        frame = data.frame
        if frame.broadcast_sibling_id is not None and data.direction != FrameDirection.DOWNSTREAM:
            return
        if isinstance(frame, UserStartedSpeakingFrame):
            self.write("TURN", "Caller speech accepted by the turn strategy")
        elif isinstance(frame, TranscriptionFrame):
            self._segment += 1
            language = getattr(frame.language, "value", frame.language) or "unknown"
            self.write(f"S{self._segment} STT language_guess={language}", frame.text)
        elif isinstance(frame, LLMContextUserTurnFrame) and not frame.speculation:
            self._caller += 1
            self._log_text(f"U{self._caller} CALLER TURN", frame.text)
        elif isinstance(frame, TTSSpeakFrame):
            self._flush_reply("generation incomplete")
            self._agent += 1
            self._reply_to = self._caller
            label = f"reply to U{self._caller}" if self._caller else "greeting"
            self._log_text(f"A{self._agent} AGENT {label} control", frame.text, source="control")
        elif isinstance(frame, LLMFullResponseStartFrame):
            self._flush_reply("previous generation incomplete")
            self._agent += 1
            self._reply_to = self._caller
        elif isinstance(frame, LLMTextFrame):
            self._reply.append(frame.text)
        elif isinstance(frame, LLMFullResponseEndFrame):
            self._flush_reply("generated")
        elif isinstance(frame, InterruptionFrame):
            if frame.metadata.get("draft_recovery"):
                return
            status = "interruption signal during agent audio" if self._speaking else "new caller speech: cancellation signal while agent audio idle"
            if self._speaking and not self._cut:
                self._cut = True
                self.interrupted_after.append(self._caller or None)
            self.write("EVENT", status)
            self._flush_reply("generation interrupted")
        elif isinstance(frame, BotStartedSpeakingFrame):
            self._speaking = True
            self._cut = False
            self.write("PLAYBACK", "Agent audio started at server output.")
        elif isinstance(frame, BotStoppedSpeakingFrame):
            self._speaking = False
            self.write("PLAYBACK", "Agent audio stopped at server output.")

    def _flush_reply(self, status: str):
        if self._reply:
            reply_to = f"reply to U{self._reply_to}" if self._reply_to else "greeting"
            self._log_text(f"A{self._agent} AGENT {reply_to} {status}", "".join(self._reply))
            self._reply.clear()


def report_stt_reconnections(stt, log):
    """Let a local caller distinguish a restored stream from a retry attempt."""
    connected_once = False

    @stt.event_handler("on_connected")
    async def connected(service):
        nonlocal connected_once
        if connected_once:
            log.write("STT", "Speech recognition reconnected.")
            await log.publish("stt-reconnected")
        connected_once = True


async def bot(runner_args: SmallWebRTCRunnerArguments):
    # The development runner installs DEBUG logging after main() starts.
    # Keep provider warnings visible while leaving the conversation readable.
    logger.remove()
    logger.add(sys.stderr, level="WARNING")
    cfg = Config.from_env()
    vertex_location = None
    if cfg.llm_model != "gemma4" and cfg.google_cloud_project and not cfg.google_api_key.get_secret_value().strip():
        vertex_location = cfg.llm_google_cloud_location or cfg.google_cloud_location
    ducker = PlaybackDucker()
    transport = SmallWebRTCTransport(
        webrtc_connection=runner_args.webrtc_connection,
        params=TransportParams(audio_in_enabled=True, audio_out_enabled=True, audio_out_filter=ducker),
    )
    context = LLMContext()
    aggregators = LLMContextAggregatorPair(
        context,
        user_params=LLMUserAggregatorParams(
            vad_analyzer=SileroVADAnalyzer(params=VADParams(start_secs=0.12, stop_secs=0.2)),
            user_idle_timeout=cfg.interview_idle_secs,
            user_turn_strategies=UserTurnStrategies(
                start=[PlaybackAwareTurnStart(ducker)],
                stop=[ContinuationAwareTurnStop(
                    user_speech_timeout=cfg.user_speech_timeout_secs,
                    continuation_grace=cfg.continuation_grace_secs,
                    can_prefetch=lambda: flow.can_prefetch(),
                )],
            ),
        ),
    )
    async with aiohttp.ClientSession() as session:
        conversation_log = ConversationLog(cfg)
        flow = InterviewFlow(cfg, conversation_log)
        llm = build_llm(cfg)
        stt = build_stt(cfg)
        if cfg.stt_provider == "elevenlabs":
            report_stt_reconnections(stt, conversation_log)
        pipeline = Pipeline([
            transport.input(), stt, aggregators.user(), flow, llm,
            build_tts(cfg, session), transport.output(), aggregators.assistant(),
        ])
        latency_log = UserBotLatencyObserver()

        @latency_log.event_handler("on_latency_breakdown")
        async def on_latency(observer, breakdown):
            conversation_log.write(
                "LATENCY", "Server output timing; includes endpointing, excludes browser playback buffering.",
            )
            lines = [line.strip() for line in breakdown.turn_contribution_lines()]
            conversation_log.latency.append(server_sample(breakdown, flow.stage, len(flow.turns) or None))
            for line in lines:
                conversation_log.write("LATENCY", line.strip())

        worker = PipelineWorker(
            pipeline, params=PipelineParams(audio_in_sample_rate=16000, audio_out_sample_rate=24000, enable_metrics=True),
            observers=[conversation_log, latency_log],
        )
        conversation_log.send = worker.queue_frames
        await flow.bind(worker, llm, aggregators, transport)

        @aggregators.user().event_handler("on_user_turn_idle")
        async def on_user_idle(aggregator):
            await flow.on_idle()

        @transport.event_handler("on_client_connected")
        async def on_connected(transport, client):
            await conversation_log.publish("call-info", mode="local voice call",
                                           stt_language=cfg.stt_language,
                                           user_speech_timeout_secs=cfg.user_speech_timeout_secs,
                                           continuation_grace_secs=cfg.continuation_grace_secs,
                                           interview_prefetch=cfg.interview_prefetch,
                                           interview_target_secs=cfg.interview_target_secs,
                                           flow="vaccine_perceptions",
                                           providers={"stt": cfg.stt_provider, "stt_model": cfg.stt_model,
                                                      "llm_model": cfg.llm_model,
                                                      "llm_vertex_location": vertex_location,
                                                      "interview_response_style": cfg.interview_response_style,
                                                      "tts": cfg.tts_provider,
                                                      "tts_model": cfg.tts_model,
                                                      "translation_model": cfg.translation_model,
                                                      "stt_language": cfg.stt_language,
                                                      "secondary_languages": cfg.stt_secondary_languages,
                                                      "stt_keyterms_profile": cfg.stt_keyterms_profile})
            print(f"[connected] STT={cfg.stt_provider}/{cfg.stt_model} "
                  f"LLM={cfg.llm_model} TTS={cfg.tts_provider}/{cfg.tts_model}", flush=True)
            async with flow.lock:
                if flow.stage is None:
                    await flow.enter("consent", "connected", "consent")

        @transport.event_handler("on_client_disconnected")
        async def on_disconnected(transport, client):
            if not flow.finishing:
                await worker.cancel()

        runner = WorkerRunner(
            handle_sigint=runner_args.handle_sigint, handle_sigterm=runner_args.handle_sigterm,
        )
        conversation_log.start()
        try:
            await runner.add_workers(worker)
            await runner.run()
        finally:
            if flow.finish_task:
                flow.finish_task.cancel()
                await asyncio.gather(flow.finish_task, return_exceptions=True)
            await conversation_log.close(flow)


if __name__ == "__main__":
    logger.remove()
    logger.add(sys.stderr, level="WARNING")
    if not {"-h", "--help"}.intersection(sys.argv):
        cfg = Config.from_env()
        try:
            cfg.validate_live()
        except ValueError as exc:
            sys.exit(str(exc))
    main()
