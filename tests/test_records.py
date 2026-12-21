"""Verify persistence, privacy and latency without provider credentials."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

from pipecat.frames.frames import (
    BotStartedSpeakingFrame, BotStoppedSpeakingFrame, InterruptionFrame, TTSSpeakFrame,
)
from pipecat.observers.user_bot_latency_observer import LatencyBreakdown, LatencyContribution, MeasuredFrom
from pipecat.processors.frame_processor import FrameDirection

from app.bot import ConversationLog
from app.config import Config
from app.records import latency_summary, save_record, server_sample


def timing(start, seconds, turn):
    spans = [LatencyContribution(key="pipeline", label="pipeline", owner="pipecat",
                                 owner_kind="pipeline", start_time=i, duration_secs=seconds / 2)
             for i in range(2)]
    return server_sample(LatencyBreakdown(measured_from=start, total_secs=seconds, contributions=spans),
                         "interview", turn)


class ReportTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.log = SimpleNamespace(
            call_id="example", transcript=[{"speaker": "caller", "text": "Ma tante."}],
            interrupted_after=[2], write=Mock(),
            latency=[timing(MeasuredFrom.CLIENT_CONNECTED, .12, 0),
                     timing(MeasuredFrom.USER_SILENCE, 1.1, 1),
                     timing(MeasuredFrom.USER_SILENCE, 2.0, 2)],
        )
        self.flow = SimpleNamespace(
            consent="granted", eligibility="adult", log=self.log, end_reason="caller_requested_stop",
            transitions=[], cfg=Config(), prefetch_events=[], evidence={},
            turns=[{"id": 1, "stage": "consent", "text": "Nandimi. J'ai 25 ans."},
                   {"id": 2, "stage": "interview", "text": "J'ai eu de la fièvre."},
                   {"id": 3, "stage": "interview", "text": "Te. C'était ma tante."},
                   {"id": 4, "stage": "interview", "text": "Stop."}],
        )
        self.client = AsyncMock()
        self.generate = self.client.aio.models.generate_content

    def test_stats_are_numeric_and_nearest_rank(self):
        self.assertEqual(latency_summary([]), {"count": 0, "median_ms": None,
                                               "p90_ms": None, "max_ms": None})
        self.assertEqual(latency_summary(reversed(range(1, 11)))["p90_ms"], 9)
        self.assertEqual(self.log.latency[1]["components_ms"], {"pipeline": 1100})
        self.assertIsNone(self.log.latency[0]["caller_turn"])

    async def test_corrections_require_both_turns_and_quotes_always_come_from_the_record(self):
        answer = {"theme": "experiences", "finding": "The aunt had fever.", "status": "corrected",
                  "source_turns": [2, 3]}
        outdated = dict(answer, source_turns=[2], status="reported", finding="The caller had fever.")
        unknown = dict(answer, source_turns=[99])
        self.generate.side_effect = [
            SimpleNamespace(text=json.dumps({"findings": [answer, outdated, unknown]})),
            SimpleNamespace(text='{"supported":[0]}'),
        ]
        record = await save_record(self.flow, self.client, self.directory)
        self.assertEqual(record, json.loads((self.directory / "example.json").read_text()))
        self.assertEqual(record["latency_summary"]["median_ms"], 1550)
        self.assertEqual(record["latency_summary"]["count"], 2)
        self.assertEqual(record["latency_summary"]["playback_interruptions"], 1)
        findings = record["interview_summary"]["findings"]
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["finding"], answer["finding"])
        self.assertEqual(findings[0]["evidence"], [{"caller_turn": t["id"], "quote": t["text"]}
                                                  for t in self.flow.turns[1:3]])
        self.assertEqual(record["interview_summary"]["discarded"], 2)
        payload = json.loads(self.generate.await_args_list[0].kwargs["contents"])
        self.assertEqual(set(payload["caller_turns"]), {"2", "3"})
        self.assertEqual(payload["interrupted_after"], [2])
        self.assertEqual(self.generate.await_count, 2)
        review = json.loads(self.generate.await_args_list[1].kwargs["contents"])
        self.assertEqual(review["findings"], [
            {"index": 0, "finding": answer["finding"], "cited": [2, 3]}
        ])
        self.assertEqual(review["caller_turns"], payload["caller_turns"])

    async def test_correction_cannot_cite_only_the_revision_or_substitute_an_unrelated_turn(self):
        self.flow.turns[0].update(stage="interview", text="Le trajet est long.")
        for interruptions, ids in [([2], [3]), ([2], [3, 3]), ([2], [1, 3]), ([], [3])]:
            with self.subTest(interruptions=interruptions, ids=ids):
                self.log.interrupted_after = interruptions
                self.generate.reset_mock()
                item = {"theme": "experiences", "finding": "The aunt had a fever.",
                        "status": "corrected", "source_turns": ids}
                self.generate.side_effect = [
                    SimpleNamespace(text=json.dumps({"findings": [item]})),
                    SimpleNamespace(text='{"supported":[0]}'),
                ]
                record = await save_record(self.flow, self.client, self.directory)
                self.assertEqual(record["interview_summary"]["findings"], [])
                self.assertEqual(record["interview_summary"]["discarded"], 1)
                self.generate.assert_awaited_once()

    def proposed(self):
        items = [
            {"theme": "preferences", "finding": "They decided to go.", "status": "reported",
             "source_turns": [5]},
            {"theme": "access", "finding": "They asked about opening hours.", "status": "reported",
             "source_turns": [5]},
        ]
        self.flow.turns[-1]["id"] = 6
        self.flow.turns.insert(-1, {"id": 5, "stage": "interview", "text": "Quels horaires ?"})
        return SimpleNamespace(text=json.dumps({"findings": items}))

    async def test_review_can_remove_an_unsupported_conclusion_but_cannot_add_a_claim(self):
        self.generate.side_effect = [self.proposed(), SimpleNamespace(text='{"supported":[1,1]}')]
        record = await save_record(self.flow, self.client, self.directory)
        summary = record["interview_summary"]
        self.assertEqual(summary["status"], "partial")
        self.assertEqual(summary["discarded"], 1)
        self.assertEqual([r["theme"] for r in summary["findings"]], ["access"])
        self.assertEqual(summary["findings"][0]["evidence"][0]["quote"], "Quels horaires ?")

    async def test_invalid_review_indexes_never_release_unchecked_claims(self):
        for bad in ("-1", "2", "true"):
            self.generate.side_effect = [self.proposed(), SimpleNamespace(text='{"supported":[' + bad + ']}')]
            record = await save_record(self.flow, self.client, self.directory)
            self.assertEqual(record["interview_summary"]["status"], "unavailable")
            self.assertFalse(record["interview_summary"]["findings"])
            self.assertTrue(record["transcript"])
            self.flow.turns.pop(-2)

    async def test_review_failure_keeps_transcript_and_withholds_proposed_claims(self):
        self.generate.side_effect = [self.proposed(), TimeoutError()]
        record = await save_record(self.flow, self.client, self.directory)
        self.assertEqual(record["interview_summary"]["status"], "unavailable")
        self.assertFalse(record["interview_summary"]["findings"])
        self.assertTrue(record["caller_turns"])
        self.assertNotIn("They decided", (self.directory / "example.json").read_text())

    async def test_rate_limit_rechecks_all_claims_on_one_fallback_model(self):
        limited = RuntimeError("provider response must not leak")
        limited.code = 429
        proposed = self.proposed()
        self.generate.side_effect = [proposed, limited, proposed, SimpleNamespace(text='{"supported":[1]}')]
        record = await save_record(self.flow, self.client, self.directory)
        summary = record["interview_summary"]
        self.assertEqual(summary["fallback_after"], "429")
        self.assertEqual(summary["model"], self.flow.cfg.extraction_fallback_model)
        self.assertEqual([r["theme"] for r in summary["findings"]], ["access"])
        self.assertEqual([a.kwargs["model"] for a in self.generate.await_args_list],
                         [self.flow.cfg.extraction_model] * 2 + [summary["model"]] * 2)
        self.assertNotIn("must not leak", json.dumps(record))

    async def test_no_fallback_on_permission_failure(self):
        forbidden = RuntimeError()
        forbidden.code = 403
        self.generate.side_effect = forbidden
        record = await save_record(self.flow, self.client, self.directory)
        self.assertEqual(record["interview_summary"]["error"], "403")
        self.generate.assert_awaited_once()

    async def test_competing_accounts_are_withheld_for_review(self):
        base = {"theme": "trust", "finding": "Trusts staff", "status": "reported", "source_turns": [3]}
        later = dict(base, finding="Does not trust staff")
        self.generate.return_value.text = json.dumps({"findings": [base, later]})
        result = await save_record(self.flow, self.client, self.directory)
        self.assertEqual(result["interview_summary"]["findings"], [])
        self.assertEqual(result["interview_summary"]["status"], "partial")
        self.generate.assert_awaited_once()

    async def test_provider_failure_leaves_readable_record(self):
        async def fail(**kwargs):
            pending = json.loads((self.directory / "example.json").read_text())
            self.assertEqual(pending["interview_summary"]["status"], "pending")
            raise TimeoutError("provider details must not appear in the record")

        self.generate.side_effect = fail
        result = await save_record(self.flow, self.client, self.directory)
        self.assertEqual(result["interview_summary"]["error"], "TimeoutError")
        self.assertEqual(result["interview_summary"]["status"], "unavailable")
        self.assertEqual(result["transcript"], self.log.transcript)
        self.assertNotIn("provider details", json.dumps(result))
        self.generate.assert_awaited_once()

    async def test_invalid_model_output_is_nonfatal(self):
        self.generate.return_value.text = "bad JSON"
        result = await save_record(self.flow, self.client, self.directory)
        self.assertEqual(result["interview_summary"]["status"], "unavailable")
        self.assertEqual(result["caller_turns"], self.flow.turns)

    async def test_ineligible_or_withdrawn_calls_have_no_research_payload(self):
        for consent, eligibility in (("granted", "under_18"), ("declined", "unconfirmed"),
                                     ("withdrawn", "adult"), ("granted", "unconfirmed")):
            self.flow.consent, self.flow.eligibility = consent, eligibility
            record = await save_record(self.flow, self.client, self.directory)
            self.assertFalse(record["transcript"] or record["topic_evidence"] or record["caller_turns"])
            self.assertEqual(record["interview_summary"]["status"], "skipped")
        self.generate.assert_not_awaited()

    async def test_gemma_interviews_keep_extraction_on_google(self):
        self.flow.cfg = Config(llm_model="gemma4")
        self.generate.return_value.text = json.dumps({"findings": []})
        result = await save_record(self.flow, self.client, self.directory)
        self.assertEqual(result["interview_summary"]["model"], "gemini-3.5-flash-lite")
        self.assertEqual(self.generate.await_args.kwargs["model"], "gemini-3.5-flash-lite")

    async def test_procedural_speech_is_logged_and_queued_for_translation(self):
        with patch("app.bot.build_translation_client"), patch("builtins.print"):
            log = ConversationLog(Config())
            frame = TTSSpeakFrame(text="Mbote.", append_to_context=True)
            await log.on_push_frame(SimpleNamespace(frame=frame, direction=FrameDirection.DOWNSTREAM))
        self.assertEqual(len(log.transcript), 1)
        line = log.transcript[0]
        self.assertEqual(line["source"], "control")
        self.assertEqual(line["speaker"], "agent")
        self.assertIsNone(line["reply_to"])
        self.assertEqual(line["text"], frame.text)
        self.assertIs(log._queue.get_nowait(), line)

    async def test_optional_extraction_can_be_disabled(self):
        self.flow.cfg.post_call_extraction = False
        result = await save_record(self.flow, self.client, self.directory)
        self.assertEqual(result["interview_summary"]["reason"], "disabled")
        self.assertTrue(result["transcript"])
        self.generate.assert_not_awaited()

    async def test_count_one_cut_per_playback_and_ignore_idle_cancellations(self):
        with patch("app.bot.build_translation_client"), patch("builtins.print"):
            log = ConversationLog(Config())
            for frame in (InterruptionFrame(), BotStartedSpeakingFrame(), InterruptionFrame(),
                          InterruptionFrame(), BotStoppedSpeakingFrame(), InterruptionFrame()):
                await log.on_push_frame(SimpleNamespace(frame=frame, direction=FrameDirection.DOWNSTREAM))
        self.assertEqual(log.interrupted_after, [None])
