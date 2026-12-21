"""Four Pipecat Flows nodes and a guard at the LLM boundary."""

import asyncio
import json
from time import monotonic

from pipecat.flows import FlowManager, NodeConfig
from pipecat.frames.frames import (
    InterruptionFrame, LLMContextFrame, LLMFullResponseEndFrame, LLMFullResponseStartFrame,
    LLMTextFrame, UserStartedSpeakingFrame, UserStoppedSpeakingFrame, VADUserStartedSpeakingFrame,
    CancelFrame, EndFrame,
    TTSSpeakFrame, UserTurnResponseCancelFrame,
)
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

from app.interview import age_answer, age_report, consent_answer, exit_intent, is_greeting, topic_evidence


# Stable procedural wording. Only substantive interview questions go to the LLM.
# These Lingala lines still need fluent human review before field use.
CONTROL_LINES = {
    "consent": (
        "Mbote. Nalingi koyoka makanisi na yo na ntina ya mangwele. "
        "Okoki koboya koyanola na motuna nyonso. Okoki kosukisa lisolo oyo ntango nyonso. "
        "Ondimi kosolola na ngai?"
    ),
    "confirm_consent": (
        "Okoki koboya koyanola na motuna nyonso to kosukisa lisolo ntango nyonso. "
        "Ondimi kosolola mpo na mangwele, ee to te?"
    ),
    "eligibility": "Ozali na mbula zomi na mwambe to koleka?",
    "confirm_eligibility": "Ozali na mbula zomi na mwambe to koleka, ee to te?",
    "idle": "Ozali naino wana?",
    "closing": "Matondi mingi mpo na ntango na yo. Tikala malamu.",
}


def participation_change(text: str, stage: str) -> str | None:
    """Use the same decisions for draft suppression and committed turns."""
    request = exit_intent(text)
    if request == "withdraw":
        return "consent_declined" if stage == "consent" else "consent_withdrawn"
    if stage == "interview":
        # Bare numbers and "no" can answer an interview question. Only a
        # personal age statement can reopen or invalidate eligibility.
        status, _ = age_report(text)
        if status == "under_18":
            return "under_18"
        if status == "unclear":
            return "eligibility_unconfirmed"
    return "caller_requested_stop" if request else None


def interview_messages(messages):
    """Retain earlier questions as a record, without demonstrating their phrasing.

    The last exchange stays verbatim for short or ambiguous answers. Never
    rewrite Pipecat's live context, the transcript or provider tool messages.
    """
    if any(not isinstance(m, dict) or m.get("role") not in {"assistant", "user"}
           or not isinstance(m.get("content"), str) or m.get("tool_calls") for m in messages):
        return messages
    questions = [i for i, m in enumerate(messages) if m["role"] == "assistant"]
    if len(questions) < 2:
        return messages
    split = questions[-1]
    record = [{"caller" if m["role"] == "user" else "interviewer": m["content"]}
              for m in messages[:split]]
    text = "Earlier interview record (oldest first)\n" + json.dumps(record, ensure_ascii=False)
    return [{"role": "user", "content": text}, *messages[split:]]


class InterviewFlow(FrameProcessor):
    """Keep policy decisions on committed turns and gate drafts before speech."""

    def __init__(self, cfg, log):
        super().__init__()
        self.cfg = cfg
        self.log = log
        self.manager = None
        self.worker = None
        self.transitions = []
        self.turns = []
        self.evidence = {}
        self.consent = "unconfirmed"
        self.eligibility = "unconfirmed"
        self.end_reason = None
        self.started = monotonic()
        self.interview_started = None
        self.seen_user_messages = 0
        self.reprompted = False
        self.idle_prompted = False
        self.finishing = False
        self.finish_task = None
        self.lock = asyncio.Lock()
        self.draft = None
        self.draft_started_at = None
        self.deferred_stop = None
        self.prefetch_events = []
        self.reply_watch = None

    @property
    def stage(self):
        return self.manager.current_node if self.manager else None

    async def bind(self, worker, llm, aggregators, transport):
        self.worker = worker
        llm.add_event_handler("on_before_push_frame", self.observe_reply)
        self.manager = FlowManager(worker=worker, llm=llm, context_aggregator=aggregators,
                                   transport=transport)
        await self.manager.initialize()

    def cancel_watch(self):
        if self.reply_watch:
            self.reply_watch.cancel()
            self.reply_watch = None

    async def observe_reply(self, llm, frame):
        # Pipecat fires this hook *after* its speculation gate. A context
        # match by itself does not prove that a draft reached the next stage.
        if self.reply_watch is None:
            return
        event = self.prefetch_events[-1]
        if isinstance(frame, LLMFullResponseStartFrame):
            event["reply_started"] = True
        elif isinstance(frame, (LLMTextFrame, LLMFullResponseEndFrame)):
            # Even one token, or an explicit end with no text (e.g. safety
            # refusal), disallows replay.
            event["reply_text"] = isinstance(frame, LLMTextFrame)
            self.cancel_watch()

    async def watch_release(self, context, event, timeout=6.0):
        await asyncio.sleep(timeout)
        async with self.lock:
            if (self.reply_watch is not asyncio.current_task() or self.finishing
                    or self.stage != "interview" or self.time_reached()):
                return
            self.reply_watch = None
            event["reissued"] = True
            self.log.write("FLOW", "Silent draft release. Canceling before one committed request.")
            # Clear the old generation before issuing the same approved turn.
            # Ordinary requests never arm this watch.
            reset = InterruptionFrame()
            reset.metadata["draft_recovery"] = True
            await self.push_frame(reset, FrameDirection.DOWNSTREAM)
            await self.push_frame(LLMContextFrame(context=context), FrameDirection.DOWNSTREAM)

    async def cleanup(self):
        self.cancel_watch()
        await super().cleanup()

    async def enter(self, name, reason, task=None):
        self.cancel_watch()
        node = NodeConfig(name=name, respond_immediately=False, task_messages=[])
        previous = self.stage
        await self.manager.set_node_from_config(node)
        if name == "interview" and self.interview_started is None:
            self.interview_started = monotonic()
        self.reprompted = False
        transition = {"from": previous, "to": name, "reason": reason,
                      "caller_turn": len(self.turns) or None,
                      "elapsed_s": round(monotonic() - self.started, 3)}
        self.transitions.append(transition)
        self.log.write("FLOW", f"{previous or 'connected'} → {name} ({reason})")
        await self.log.publish("flow-state", **transition)
        if task:
            await self.speak_control(task)

    async def speak_control(self, task):
        frame = TTSSpeakFrame(text=CONTROL_LINES[task], append_to_context=True)
        await self.push_frame(frame, FrameDirection.DOWNSTREAM)

    def time_reached(self):
        return (self.interview_started is not None and
                monotonic() - self.interview_started >= self.cfg.interview_target_secs)

    def can_prefetch(self):
        return self.cfg.interview_prefetch and self.stage == "interview" and not self.finishing and not self.time_reached()

    async def finish(self, reason):
        if self.finishing:
            return
        self.finishing = True
        self.end_reason = reason
        await self.enter("closing", reason, "closing")
        await self.worker.stop_when_done()
        self.finish_task = asyncio.create_task(self.watch_finish())

    async def watch_finish(self):
        try:
            await asyncio.wait_for(self.worker.wait(), timeout=15)
        except TimeoutError:
            self.log.write("FLOW", "Goodbye drain timed out. Closing the connection.")
            await self.worker.cancel()

    async def reprompt_or_close(self, reason):
        if self.reprompted:
            await self.finish(reason)
        else:
            self.reprompted = True
            await self.speak_control(f"confirm_{self.stage}")

    async def on_idle(self):
        async with self.lock:
            self.cancel_watch()
            if self.stage in {"consent", "eligibility"}:
                await self.reprompt_or_close(f"{self.stage}_unconfirmed")
            elif self.stage == "interview":
                if self.time_reached() or self.idle_prompted:
                    await self.finish("time_target" if self.time_reached() else "caller_idle")
                else:
                    self.idle_prompted = True
                    await self.speak_control("idle")

    async def process_frame(self, frame, direction):
        await super().process_frame(frame, direction)
        if isinstance(frame, (InterruptionFrame, UserStartedSpeakingFrame,
                              VADUserStartedSpeakingFrame, CancelFrame, EndFrame)):
            self.cancel_watch()
        if direction != FrameDirection.DOWNSTREAM:
            await self.push_frame(frame, direction)
            return
        if isinstance(frame, (InterruptionFrame, UserTurnResponseCancelFrame)) and self.draft is not None:
            self.record_draft("withdrawn")
            # The cancellation itself tells Pipecat to discard the draft.
            await self.push_frame(frame, direction)
            await self.forward_deferred_stop(direction)
            return
        if isinstance(frame, UserStoppedSpeakingFrame) and self.draft is not None:
            # Pipecat normally releases on this event. Wait for the committed
            # context and our policy decision before letting it reach Gemini.
            self.deferred_stop = frame
            return
        if not isinstance(frame, LLMContextFrame):
            await self.push_frame(frame, direction)
            return
        async with self.lock:
            self.cancel_watch()
            if self.stage is None or self.finishing:
                return
            messages = frame.context.get_messages()
            users = [m for m in messages if isinstance(m, dict) and m.get("role") == "user"]
            if frame.speculation:
                if len(users) > self.seen_user_messages and users:
                    await self.prefetch(frame, users[-1].get("content"), direction)
                return
            if len(users) <= self.seen_user_messages:
                return
            self.seen_user_messages = len(users)
            text = users[-1].get("content")
            if not isinstance(text, str) or not text.strip():
                return
            self.idle_prompted = False
            turn_id = len(self.turns) + 1
            self.turns.append({"id": turn_id, "stage": self.stage, "text": text})
            reason = participation_change(text, self.stage)
            if reason:
                if reason in {"consent_declined", "consent_withdrawn"}:
                    self.consent = "declined" if self.stage == "consent" else "withdrawn"
                elif reason == "under_18":
                    self.eligibility = "under_18"
                elif reason == "eligibility_unconfirmed":
                    self.eligibility = "unconfirmed"
                await self.discard_draft(reason, direction)
                if reason == "eligibility_unconfirmed" and not exit_intent(text):
                    await self.enter("eligibility", reason, "confirm_eligibility")
                    self.reprompted = True
                else:
                    await self.finish(reason)
            elif self.stage == "consent":
                await self.handle_consent(text, frame, direction)
            elif self.stage == "eligibility":
                await self.handle_age(age_answer(text), frame, direction)
            elif self.stage == "interview":
                self.add_evidence(topic_evidence(text), turn_id)
                if self.time_reached():
                    await self.discard_draft("time_target", direction)
                    await self.finish("time_target")
                else:
                    await self.respond(self.response_context(frame.context), direction)

    async def prefetch(self, frame, text, direction):
        if (not self.can_prefetch() or self.draft is not None or
                not isinstance(text, str) or not text.strip()
                or participation_change(text, self.stage)):
            return
        self.draft = self.response_context(frame.context)
        self.draft_started_at = monotonic()
        await self.push_frame(LLMContextFrame(context=self.draft, speculation=True), direction)

    def record_draft(self, outcome):
        self.prefetch_events.append({"outcome": outcome,
                                     "lead_ms": round((monotonic() - self.draft_started_at) * 1000)})
        self.draft = None
        self.draft_started_at = None

    async def forward_deferred_stop(self, direction):
        frame = self.deferred_stop
        self.deferred_stop = None
        if frame:
            await self.push_frame(frame, direction)

    async def discard_draft(self, reason, direction):
        if self.draft is not None:
            self.record_draft(reason)
            await self.push_frame(UserTurnResponseCancelFrame(), direction)
        await self.forward_deferred_stop(direction)

    async def handle_consent(self, text, frame, direction):
        answer = consent_answer(text)
        if answer == "declined":
            self.consent = "declined"
            await self.finish("consent_declined")
        elif answer == "granted":
            self.consent = "granted"
            # Consent alone cannot double as an answer to the age question.
            status, _ = age_report(text)
            decided = status in {"adult", "under_18"}
            await self.enter("eligibility", "consent_granted", None if decided else "eligibility")
            if decided:
                await self.handle_age(status, frame, direction)
        elif not is_greeting(text):
            await self.reprompt_or_close("consent_unconfirmed")

    async def handle_age(self, answer, frame, direction):
        if answer == "adult":
            self.eligibility = "adult"
            resuming = self.interview_started is not None
            if not resuming:
                for turn in self.turns:
                    self.add_evidence(topic_evidence(turn["text"]), turn["id"])
            await self.enter("interview", "18_plus_reconfirmed" if resuming else "18_plus_confirmed")
            if self.time_reached():
                await self.finish("time_target")
            else:
                await self.respond(self.response_context(frame.context), direction)
        elif answer == "under_18":
            self.eligibility = "under_18"
            await self.finish("under_18")
        else:
            await self.reprompt_or_close("eligibility_unconfirmed")

    def add_evidence(self, topics, turn_id):
        for topic, text in topics.items():
            self.evidence.setdefault(topic, []).append({"caller_turn": turn_id, "text": text})

    def response_context(self, context):
        history = interview_messages(context.get_messages())
        return LLMContext(messages=history, tools=context.tools, tool_choice=context.tool_choice)

    async def respond(self, current, direction):
        if (self.draft is not None and self.deferred_stop is not None and
                self.draft.get_messages() == current.get_messages()):
            self.record_draft("used")
            self.reply_watch = asyncio.create_task(self.watch_release(current, self.prefetch_events[-1]))
            await self.forward_deferred_stop(direction)
            return
        await self.discard_draft("committed_context_changed", direction)
        await self.push_frame(LLMContextFrame(context=current), direction)
