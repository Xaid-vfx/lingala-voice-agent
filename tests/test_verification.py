"""Offline provider, translation and replay checks."""

import asyncio
import hashlib
import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from google.genai import types
import httpx

import numpy as np
from pipecat.frames.frames import LLMContextUserTurnFrame, TranscriptionFrame, UserStartedSpeakingFrame
from pipecat.processors.frame_processor import FrameDirection
from app.bot import ConversationLog
from app.config import Config
from app.playback import AudioMonitor
from app.services import InterviewGemini, InterviewVertex, build_llm, build_translation_client, interview_system_prompt
from app.translation import translate
from harness import fixture_path, load_scenario, make_clip, read_pcm, script_difference


class LiveSettingsTests(unittest.TestCase):
    def test_missing_settings_list_names_only(self):
        with self.assertRaisesRegex(ValueError, "ELEVENLABS_API_KEY, GOOGLE_API_KEY, TTS_VOICE_ID"):
            Config(google_api_key=" ").validate_live()
        with self.assertRaisesRegex(ValueError, "Missing GOOGLE_API_KEY") as error:
            Config(elevenlabs_api_key="private-value", tts_voice_id="Bill").validate_live()
        self.assertNotIn("private-value", str(error.exception))

    def test_provider_combinations(self):
        speech = dict(elevenlabs_api_key="example", tts_voice_id="Bill")
        Config(**speech, google_api_key="example").validate_live()
        Config(**speech, google_cloud_project="example").validate_live()
        Config(stt_provider="gemini", tts_provider="gemini", google_api_key="example").validate_live()
        with self.assertRaisesRegex(ValueError, "SARVAM_API_KEY"):
            Config(**speech, google_api_key="example", llm_model="gemma4").validate_live()


class ProviderError(Exception):
    def __init__(self, code):
        self.code = code


class EmptyResponseTests(unittest.IsolatedAsyncioTestCase):
    def chunk(self, text=None, reason="STOP"):
        content = types.Content(parts=[types.Part(text=text)]) if text is not None else None
        return types.GenerateContentResponse(candidates=[types.Candidate(content=content, finish_reason=reason)])

    async def replay(self, replies, service=InterviewGemini):
        requests = []
        context = object()

        async def stream(_, incoming):
            self.assertIs(incoming, context)
            requests.append(incoming)
            for chunk in replies[len(requests) - 1]:
                if isinstance(chunk, BaseException):
                    raise chunk
                yield chunk

        # Both Google services share the same Pipecat streaming implementation.
        with patch("pipecat.services.google.llm.GoogleLLMService._stream_response", stream):
            result = [c async for c in service._stream_response(object.__new__(service), context)]
        return len(requests), result

    @patch("app.services.logger")
    async def test_empty_stop_retries_once_on_both_connections(self, log):
        for service in (InterviewVertex, InterviewGemini):
            answer = self.chunk("Malamu")
            for reason in ("STOP", "MALFORMED_RESPONSE"):
                count, output = await self.replay([[self.chunk(reason=reason)], [answer]], service)
                self.assertEqual(count, 2)
                self.assertEqual(output, [answer])
        count, _ = await self.replay([[self.chunk()], [self.chunk()]])
        self.assertEqual(count, 2)
        log.error.assert_called_once()

    @patch("app.services.logger")
    async def test_zero_length_text_retries_only_when_nothing_was_emitted(self, log):
        for service in (InterviewGemini, InterviewVertex):
            empty = self.chunk("")
            answer = self.chunk("Mbote")
            count, output = await self.replay([[empty], [answer]], service)
            self.assertEqual((count, output), (2, [answer]))
            count, output = await self.replay([[self.chunk("Mbote", None), empty]], service)
            self.assertEqual(count, 1)
            count, output = await self.replay([[self.chunk("", "SAFETY")]], service)
            self.assertEqual(count, 1)
            count, output = await self.replay([[empty], [empty]], service)
            self.assertEqual(count, 2)
        self.assertEqual(log.error.call_count, 2)

    async def test_partial_refused_tool_and_cancelled_streams_never_restart(self):
        tool = types.GenerateContentResponse(candidates=[types.Candidate(
            content=types.Content(parts=[types.Part(function_call=types.FunctionCall(name="tool"))]))])
        for chunks in ([self.chunk("Mbote", None), self.chunk()], [self.chunk(reason="SAFETY")],
                       [self.chunk("Partial", "MALFORMED_RESPONSE")], [tool, self.chunk()],
                       [self.chunk(reason="MAX_TOKENS")]):
            count, output = await self.replay([chunks])
            self.assertEqual((count, output), (1, chunks))
        with self.assertRaises(asyncio.CancelledError):
            await self.replay([[self.chunk(), asyncio.CancelledError()]])

    @patch("app.services.logger")
    async def test_broken_connection_only_retries_before_any_response(self, log):
        for service in (InterviewGemini, InterviewVertex):
            for exc in (httpx.WriteError, httpx.ReadError, httpx.RemoteProtocolError):
                answer = self.chunk("Mbote")
                count, output = await self.replay([[exc("closed")], [answer]], service)
                self.assertEqual((count, output), (2, [answer]))
                with self.assertRaises(exc):
                    await self.replay([[self.chunk("Partial", None), exc("closed")]], service)
                with self.assertRaises(exc):
                    await self.replay([[exc("closed")], [exc("again")]], service)
        with self.assertRaises(asyncio.CancelledError):
            await self.replay([[asyncio.CancelledError()]])


class FirstChunkTests(unittest.IsolatedAsyncioTestCase):
    """Exercise Pipecat's real retry loop with a local, controllable stream."""

    async def asyncSetUp(self):
        self.llm = build_llm(Config(google_api_key="offline"))
        self.addCleanup(self.llm._client.close)
        self.addAsyncCleanup(self.llm._client.aio.aclose)
        self.assertEqual(self.llm._retry_timeout_secs, 1.6)
        self.assertEqual(self.llm._stream_idle_timeout_secs, 4.0)
        self.llm._retry_timeout_secs = .025
        self.llm._stream_idle_timeout_secs = .10
        self.started = asyncio.Event()
        self.closed = asyncio.Event()
        self.chunk = types.GenerateContentResponse(candidates=[
            types.Candidate(content=types.Content(parts=[types.Part(text="Mbote")]))
        ])

    async def stall(self):
        self.started.set()
        try:
            await asyncio.Event().wait()
        finally:
            self.closed.set()
        yield  # An async generator whose first chunk never arrives.

    async def collect(self):
        return [part async for part in self.llm._stream_response(None)]

    async def test_retry_a_stalled_first_chunk_once_and_close_the_old_stream(self):
        async def success():
            self.assertTrue(self.closed.is_set())
            yield self.chunk
        with patch.object(self.llm, "_stream_content", side_effect=[self.stall(), success()]) as calls:
            self.assertEqual(await self.collect(), [self.chunk])
            self.assertEqual(calls.await_count, 2)

    async def test_interruption_during_first_chunk_wait_never_retries(self):
        with patch.object(self.llm, "_stream_content", return_value=self.stall()) as calls:
            job = asyncio.create_task(self.collect())
            await asyncio.wait_for(self.started.wait(), timeout=1)
            job.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await job
            self.assertTrue(self.closed.is_set())
            calls.assert_awaited_once()

    async def test_mid_sentence_timeout_never_restarts_speech(self):
        async def partial():
            yield self.chunk
            await asyncio.Event().wait()
        with patch.object(self.llm, "_stream_content", return_value=partial()) as calls:
            stream = self.llm._stream_response(None)
            self.assertEqual(await anext(stream), self.chunk)
            with self.assertRaises(TimeoutError):
                await anext(stream)
            calls.assert_awaited_once()


class Verification(unittest.IsolatedAsyncioTestCase):
    def test_default_interview_uses_minimal_thinking_without_example_replies(self):
        cfg = Config(google_cloud_project="offline")
        with patch("app.services.InterviewVertex") as vertex:
            build_llm(cfg)
        options = vertex.call_args.kwargs["http_options"].retry_options
        self.assertIn(429, options.http_status_codes)
        self.assertEqual(options.attempts, 2)
        settings = vertex.call_args.kwargs["settings"]
        self.assertEqual(settings.system_instruction, interview_system_prompt(cfg))
        self.assertEqual(settings.model, "gemini-3.1-flash-lite")
        self.assertNotEqual(settings.model, cfg.translation_model)
        self.assertNotEqual(cfg.extraction_model, cfg.extraction_fallback_model)
        self.assertEqual(settings.thinking.thinking_level, "minimal")
        self.assertIn("Use their latest correction", interview_system_prompt(cfg))
        self.assertNotIn("Agent:", interview_system_prompt(cfg))
        self.assertIn("one short, neutral, open question", interview_system_prompt(cfg))

    def test_background_requests_support_the_developer_api(self):
        with patch("app.services.genai.Client") as client:
            build_translation_client(Config(google_api_key="test-key"))
        args = client.call_args.kwargs
        self.assertEqual(args["api_key"], "test-key")
        self.assertFalse(args.get("vertexai"))
        self.assertGreaterEqual(args["http_options"].timeout, 10_000)
        self.assertEqual(args["http_options"].retry_options.attempts, 1)

    def test_gemini_key_path_uses_minimal_for_lite_only(self):
        for model, expected in (("gemini-3.5-flash-lite", "minimal"),
                                ("gemini-3.1-flash-lite", "minimal"),
                                ("gemini-3.8-flash", "low")):
            with self.subTest(model=model), patch("app.services.InterviewGemini") as google:
                build_llm(Config(google_api_key="offline", llm_model=model))
                self.assertEqual(google.call_args.kwargs["settings"].thinking.thinking_level, expected)

    def test_gemma_requires_explicit_opt_in_and_a_separate_key(self):
        cfg = Config(llm_model="gemma4", google_api_key="google-test")
        with self.assertRaisesRegex(ValueError, "SARVAM_API_KEY"):
            build_llm(cfg)
        cfg = Config(llm_model="gemma4", google_api_key="google-test", sarvam_api_key="sarvam-test")
        with patch("pipecat.services.sarvam.llm.SarvamLLMService.__init__", return_value=None) as init:
            build_llm(cfg)
        self.assertEqual(init.call_args.kwargs["api_key"], "sarvam-test")
        settings = init.call_args.kwargs["settings"]
        self.assertEqual(settings.model, "gemma4")
        self.assertEqual(settings.system_instruction, interview_system_prompt(cfg))
        self.assertTrue(settings.use_provider_thinking_default)

    def test_sample_only_replays_the_saved_caller(self):
        scenario = load_scenario("sample")
        for clip in scenario["recordings"]:
            metadata = json.loads(fixture_path(clip).with_suffix(".json").read_text())
            self.assertEqual(metadata["voice_id"], scenario["caller_voice_id"])
            self.assertEqual(metadata["pcm_sha256"], hashlib.sha256(read_pcm(clip["id"])).hexdigest())
        for step in scenario["steps"]:
            self.assertEqual(hashlib.sha256(make_clip(step)).hexdigest(), step["pcm_sha256"])
        self.assertEqual(sum(bool(s.get("interrupt")) for s in scenario["steps"]), 1)

    def test_script_difference_tolerates_spacing_but_exposes_negation(self):
        self.assertEqual(script_difference('Ezali ndeko na ngai.', 'Ezalindeko nangai'), 0)
        self.assertGreater(script_difference('Natyelaka motema.', 'Natyelaka motema te.'), 0)
    def test_audio_monitor_mixes_both_sources_and_limits_volume(self):
        monitor = AudioMonitor(muted=True)
        monitor.muted = False  # Exercise the mixer without opening hardware.
        pcm = np.full(320, 32767, dtype='<i2').tobytes()
        monitor.push('caller', pcm)
        monitor.push('agent', pcm)
        output = np.zeros((320, 1), dtype=np.float32)
        monitor.callback(output, 320, None, SimpleNamespace(output_underflow=False))
        self.assertTrue(np.all(output == 1))
        self.assertEqual(monitor.frames_played, {'caller': 320, 'agent': 320})

    def test_audio_monitor_discards_a_stale_backlog(self):
        monitor = AudioMonitor(muted=True)
        monitor.muted = False
        for _ in range(30):
            monitor.push('agent', np.zeros(320, dtype='<i2').tobytes())
        self.assertGreater(monitor.dropped_blocks, 0)
        self.assertLessEqual(sum(map(len, monitor.buffers['agent'])), 3520)

    async def test_translation_retries_transient_error_but_not_auth_error(self):
        generate = AsyncMock(side_effect=[ProviderError(503), SimpleNamespace(
            text='{"english":"I do not trust nurses.","uncertain":false}')])
        client = SimpleNamespace(aio=SimpleNamespace(models=SimpleNamespace(generate_content=generate)))
        notices = []
        result = await translate(client, 'gemini-2.5-flash', 'quoted speech', notices.append)
        self.assertEqual(result.english, 'I do not trust nurses.')
        self.assertEqual(generate.await_count, 2)
        self.assertIn('503', notices[0])
        generate.reset_mock(side_effect=True)
        generate.side_effect = ProviderError(401)
        with self.assertRaises(ProviderError):
            await translate(client, 'gemini-2.5-flash', 'quoted speech', notices.append)
        self.assertEqual(generate.await_count, 1)

    async def test_only_an_accepted_turn_enters_translation(self):
        with patch('app.bot.build_translation_client'), patch('builtins.print'):
            log = ConversationLog(Config())
            for frame in [UserStartedSpeakingFrame(),
                          TranscriptionFrame(text='First fragment.', user_id='', timestamp=''),
                          TranscriptionFrame(text='Second fragment.', user_id='', timestamp=''),
                          LLMContextUserTurnFrame(text='First fragment. Second fragment.', timestamp='')]:
                await log.on_push_frame(SimpleNamespace(frame=frame, direction=FrameDirection.DOWNSTREAM))
        self.assertEqual(log._caller, 1)
        self.assertEqual(log._queue.qsize(), 1)
        record = log._queue.get_nowait()
        self.assertEqual(record['text'], 'First fragment. Second fragment.')
        self.assertIn('U1', record['label'])

    async def test_word_boundary_repair_reaches_translation_and_preserves_raw_stt(self):
        raw = "Na banga ka mangwelete. Ezali kozanga ntango."
        fixed = "Nabangaka mangwele te. Ezali kozanga ntango."
        gloss = SimpleNamespace(english="I'm not afraid of vaccination. It is a lack of time.", uncertain=False)
        with patch('app.bot.build_translation_client'), patch('builtins.print'), patch(
            'app.bot.translate', new=AsyncMock(return_value=gloss),
        ) as translate_call:
            log = ConversationLog(Config())
            log._log_text("U1 CALLER TURN", raw)
            worker = asyncio.create_task(log._translate())
            try:
                await asyncio.wait_for(log._queue.join(), timeout=1)
            finally:
                worker.cancel()
                await asyncio.gather(worker, return_exceptions=True)
        self.assertEqual(translate_call.await_args.args[2], fixed)
        self.assertEqual(log.transcript[0]['text'], raw)
        self.assertEqual(log.transcript[0]['translation_source'], fixed)
        self.assertEqual(log.transcript[0]['english'], gloss.english)

    async def test_fallback_translation_is_explicitly_uncertain(self):
        generate = AsyncMock(side_effect=[ProviderError(504), SimpleNamespace(
            text='{"english":"Thank you very much.","uncertain":false}')])
        client = SimpleNamespace(aio=SimpleNamespace(models=SimpleNamespace(generate_content=generate)))
        cfg = Config()
        result = await translate(client, cfg.translation_model, 'Matondi mingi.', lambda note: None,
                                 fallback_model=cfg.translation_fallback_model)
        self.assertTrue(result.uncertain)
        self.assertIn('Fallback model', result.english)
        self.assertNotEqual(cfg.translation_model, cfg.translation_fallback_model)
        self.assertEqual(generate.call_args_list[1].kwargs['model'], cfg.translation_fallback_model)


if __name__ == '__main__':
    unittest.main()
