"""Offline policy checks through the installed Pipecat FlowManager."""

import asyncio
import json
from types import SimpleNamespace
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, Mock

from pipecat.adapters.llm.services.gemini_adapter import GeminiLLMAdapter
from pipecat.clocks.system_clock import SystemClock
from pipecat.frames.frames import (
    InterruptionFrame, LLMContextFrame, LLMRunFrame, TTSSpeakFrame,
    LLMFullResponseStartFrame, LLMFullResponseEndFrame, LLMTextFrame, VADUserStartedSpeakingFrame,
    UserStoppedSpeakingFrame, UserTurnResponseCancelFrame,
)
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineWorker
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.frame_processor import FrameDirection, FrameProcessorSetup
from pipecat.utils.asyncio.task_manager import TaskManager

from app.config import Config
from app.services import interview_system_prompt
from app.interview import age_answer, consent_answer, explicit_age, stop_requested
from app.interview_flow import CONTROL_LINES, InterviewFlow, interview_messages
from app.records import save_record


class InterviewPolicyTests(unittest.TestCase):
    def test_older_exchanges_remain_attributed_and_latest_correction_stays_verbatim(self):
        messages = [
            {"role": "assistant", "content": "Nani abengaki?"},
            {"role": "user", "content": "Mon frère."},
            {"role": "assistant", "content": "Alobaki nini?"},
            {"role": "user", "content": "Te, namikosi."},
            {"role": "user", "content": "C'était ma sœur."},
        ]
        original = json.dumps(messages)
        request = interview_messages(messages)
        record = json.loads(request[0]["content"].split("\n", 1)[1])
        self.assertEqual(record, [{"interviewer": "Nani abengaki?"}, {"caller": "Mon frère."}])
        self.assertEqual(request[1:], messages[2:])
        self.assertEqual(json.dumps(messages), original)
        with_tool = [*messages, {"role": "tool", "content": "result"}]
        self.assertIs(interview_messages(with_tool), with_tool)

    def test_consent_requires_explicit_agreement(self):
        self.assertEqual(consent_answer("Nandimi te."), "declined")
        self.assertEqual(consent_answer("Sure, tell me more."), "unclear")
        self.assertEqual(consent_answer("Yes, I am 25."), "granted")
        self.assertEqual(consent_answer("Mbote."), "unclear")

    def test_age_boundary_and_ambiguous_self_report(self):
        for answer, expected in [("J'ai dix-sept ans", "under_18"), ("18", "adult"),
                                 ("Yes, I am 17", "under_18"), ("My sister is 25", "unclear"),
                                 ("I am 17. I am 18", "unclear"), ("I am turning 18", "unclear"),
                                 ("I am 18 months old", "unclear"), ("Cela dépend", "unclear")]:
            with self.subTest(answer=answer):
                self.assertEqual(age_answer(answer), expected)
        self.assertEqual(explicit_age("Yo. Nandimi kosolola nayo. Nazali na mibu tukumi bale na mitano."), 25)

    def test_age_nouns_including_the_one_used_by_the_agent(self):
        for noun in ("mibu", "mbula"):
            for words, years in [("zomi na sambo", 17), ("zomi na mwambe", 18),
                                 ("29", 29), ("tuku mibale na libwa", 29), ("tuku misato", 30)]:
                text = f"Ee, nazali na {noun}, {words}."
                self.assertEqual(explicit_age(text), years)
                self.assertEqual(age_answer(text), "adult" if years >= 18 else "under_18")
            self.assertNotEqual(age_answer(f"Mama azali na {noun} 30"), "adult")
            self.assertNotEqual(age_answer(f"Nazali na {noun} 18 lobi"), "adult")
        self.assertNotEqual(age_answer("Nazali na bana tuku mibale"), "adult")

    def test_refusal_beats_an_earlier_yes_even_across_languages(self):
        for text in ("Oui, mais je ne veux pas participer.", "Nandimi mais je ne veux pas participer",
                     "Nandimi. Je ne souhaite plus continuer.", "Oui, en fait non.",
                     "Yes, but I don't want to participate.", "Iyo, nandimi te."):
            with self.subTest(text=text):
                self.assertEqual(consent_answer(text), "declined")
        for text in ("Oui, peut-être.", "Nandimi soki ...", "Yes, if it is anonymous.",
                     "J'accepte seulement si vous payez.", "Oui, je ne sais pas.", "She said yes"):
            with self.subTest(text=text):
                self.assertEqual(consent_answer(text), "unclear")

    def test_detached_acknowledgment_needs_explicit_consent(self):
        self.assertEqual(consent_answer("Io."), "unclear")
        self.assertEqual(consent_answer("Io. Nandimi kosolola nayo te."), "declined")
        for age in ("tukumi bale na mitano", "tuku mibale na mitano", "tukumi, bale, na mitano"):
            text = f"Io. Nandimi kosolola nayo. Nazali na mibu, {age}."
            self.assertEqual(consent_answer(text), "granted")
            self.assertEqual(explicit_age(text), 25)

    def test_age_means_present_age_only(self):
        for text in ("J'ai 18 ans demain.", "J’ai dix-huit ans dans trois jours.",
                     "J'ai 18 ans, demain.", "I am 18 years old next week",
                     "Nazali na mibu 18 lobi.", "J'ai 18 ans et j'ai 17 ans.",
                     "I am 18 months old", "J'ai 18 ans de carrière"):
            with self.subTest(text=text):
                self.assertNotEqual(age_answer(text), "adult")
                self.assertIsNone(explicit_age(text))
        for text in ("J'ai 18 ans.", "Nandimi et j’ai vingt-cinq ans.",
                     "I am 18 years old", "Nazali na mibu zomi na mwambe."):
            with self.subTest(text=text):
                self.assertEqual(age_answer(text), "adult")

    def test_stop_requires_a_request_about_participation(self):
        for text in ("Stop.", "S’il vous plaît, arrêtez.", "Please stop.",
                     "Je préfère arrêter ici.", "Je ne veux plus continuer.",
                     "Nalingi kokoba te.", "Tosukisa lisolo.", "Je retire mon consentement.",
                     "Oui mais je souhaite arrêter.", "I want to stop the interview."):
            with self.subTest(text=text):
                self.assertTrue(stop_requested(text))
        for text in ("Je ne veux pas arrêter.", "Je veux arrêter de fumer.",
                     "I want to stop worrying about vaccines.", "At the bus stop.",
                     "Il a dit stop.", "Non, c’était ma tante.", "Je ne veux pas dire qui.",
                     "Stop asking about my family.", "Nalingi kosukisa lisolo te."):
            with self.subTest(text=text):
                self.assertFalse(stop_requested(text))

    def test_recognizer_comma_can_split_explicit_lingala_age(self):
        self.assertEqual(explicit_age("Yo. Nandimi kosolola nayo. Nazali na mibu, tuku mibale na mitano."), 25)
        self.assertEqual(age_answer("Nazali na mibu, zomi na sambo."), "under_18")
        self.assertIsNone(explicit_age("Nazali na mibu, 18 ans demain."))
        self.assertIsNone(explicit_age("Nazali na bana, 25."))

    def test_interruption_correction_differs_from_a_stop_request(self):
        self.assertTrue(stop_requested("Nalingi kosukisa lisolo awa. Matondi mingi."))
        self.assertTrue(stop_requested("Na lingi kosukisa lisolo awa. Matondi mingi."))
        self.assertFalse(stop_requested("Te. Ezali ngai te. Ezali ndeko na ngai."))
        self.assertFalse(stop_requested("Nalingi kosukisa lisolo te."))
        self.assertFalse(stop_requested("Na lingi kosukisa lisolo te."))

    def test_initial_yes_does_not_override_refusal_or_a_condition(self):
        for answer in ("Oui, mais finalement non. J'ai 25 ans.",
                       "Oui mais je préfère refuser. J'ai 25 ans.",
                       "Nandimi kasi en fait te", "Oui mais non merci"):
            with self.subTest(answer=answer):
                self.assertEqual(consent_answer(answer), "declined")
        for answer in ("Oui, mais seulement si je reste anonyme.", "Oui mais…",
                       "Nandimi kasi nayebi te.", "Oui mais j’hésite encore."):
            with self.subTest(answer=answer):
                self.assertEqual(consent_answer(answer), "unclear")

    def test_age_qualifiers_and_repairs_survive_transcription_punctuation(self):
        for join in (" ", ", ", ". "):
            for tail in ("dans deux jours", "enfin 17", "pardon dix-sept ans", "ou 16 ans"):
                text = "J'ai 18 ans" + join + tail
                with self.subTest(text=text):
                    self.assertIsNone(explicit_age(text))
                    self.assertEqual(age_answer(text), "unclear")
            for lead in ("En fait", "Pardon", "Euh"):
                self.assertEqual(age_answer(lead + join + "j’ai 17 ans."), "under_18")

    def test_self_age_does_not_capture_past_events_children_or_counts(self):
        for text in ("Quand j'avais 16 ans", "Je disais que j’ai 16 ans",
                     "Ma fille a 14 ans", "J’ai 16 vaccins", "J’ai 17 ans de métier",
                     "Je n'ai pas 17 ans", "J’ai 2 enfants de 17 ans"):
            with self.subTest(text=text):
                self.assertEqual(age_answer(text), "unclear")
        self.assertEqual(age_answer("J'ai dix-neuf ans"), "adult")
        self.assertEqual(age_answer("Je n’ai que 17 ans"), "under_18")
        self.assertEqual(age_answer("Je n’ai pas encore 18 ans"), "under_18")

    def test_exit_intent_composes_with_modal_target_and_polarity(self):
        for verb in ("veux", "souhaite", "voudrais", "préfère"):
            for action in ("retirer mon consentement", "arrêter l’entretien", "terminer la conversation"):
                with self.subTest(verb=verb, action=action):
                    self.assertTrue(stop_requested(f"Je {verb} {action}, merci."))
                    self.assertFalse(stop_requested(f"Je ne {verb} pas {action}."))
        for text in ("Je veux retirer mon enfant de l'étude", "Elle veut arrêter l'entretien",
                     "Il a dit que je veux arrêter", "Je veux arrêter de parler de mes enfants",
                     "Nalingi kosukisa lisolo te", "Je refuse le vaccin"):
            self.assertFalse(stop_requested(text), text)

    def test_same_sentence_mixed_gates_preserve_meaning(self):
        statement = "Nandimi kosolola na yo et j'ai 25 ans."
        self.assertEqual(consent_answer(statement), "granted")
        self.assertEqual(explicit_age(statement), 25)
        self.assertEqual(consent_answer("Nandimi kosolola na yo mais je n’accepte pas."), "declined")
        self.assertEqual(age_answer("Nazali na dix-sept ans."), "under_18")
        self.assertEqual(age_answer("J'ai mibu zomi na mwambe."), "adult")
        self.assertEqual(age_answer("Nazali na 18 vaccins."), "unclear")
        self.assertTrue(stop_requested("Nalingi terminer l’entretien awa."))
        self.assertFalse(stop_requested("Nalingi terminer l’entretien te sikoyo."))

    def test_consent_conditions_apply_to_the_whole_answer(self):
        for text in ("Oui, à condition de rester anonyme. J'ai 25 ans.",
                     "Nandimi, j'ai 30 ans, sous réserve de confidentialité.",
                     "J’accepte, pourvu que mon nom reste secret."):
            with self.subTest(text=text):
                self.assertEqual(consent_answer(text), "unclear")
        self.assertEqual(consent_answer("Oui, j’ai seulement 18 ans."), "granted")

    def test_age_repairs_do_not_lose_the_second_number(self):
        for text in ("Oui, j'ai 18 ans, je veux dire 17 ans.",
                     "Oui, j'ai 18 ans. Pardon, j'en ai 17.",
                     "Nazali na mbula zomi na mwambe, je rectifie, dix-sept ans."):
            with self.subTest(text=text):
                self.assertEqual(age_answer(text), "unclear")
                self.assertIsNone(explicit_age(text))
        self.assertEqual(age_answer("J’ai 25 ans, ma fille a 17 ans."), "adult")
        self.assertEqual(age_answer("J’ai 25 ans, en fait 2 enfants."), "adult")
        self.assertEqual(age_answer("Je viens d’avoir dix-sept ans."), "under_18")

    def test_requests_are_scoped_to_the_call_and_the_speaker(self):
        for text in ("Je retire mon consentement à participer à votre enquête.",
                     "Je ne veux plus participer à votre enquête.",
                     "Je ne souhaite plus que vous gardiez mes réponses.",
                     "Peux-tu arrêter cette discussion ?",
                     "Matondi, je souhaite mettre fin à cet entretien.",
                     "Est-ce qu’on peut en rester là ?"):
            self.assertTrue(stop_requested(text), text)
        for text in ("Je retire mon consentement à la vaccination.",
                     "Mon frère a dit : « je retire mon consentement ».",
                     "Elle me dit : « arrêtez ».", "Je ne veux pas mettre fin à l’entretien.",
                     "Pouvez-vous arrêter de parler de ma fille ?", "Je ne veux pas répondre.",
                     "Je ne veux plus répondre à cette question."):
            self.assertFalse(stop_requested(text), text)


class FlowTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.queue = []
        self.log = SimpleNamespace(write=Mock(), publish=AsyncMock(), transcript=[])
        self.flow = InterviewFlow(Config(interview_target_secs=60), self.log)
        worker = PipelineWorker(Pipeline([self.flow]))
        await self.flow.setup(FrameProcessorSetup(SystemClock(), TaskManager(), worker))
        self.addAsyncCleanup(self.flow.cleanup)
        worker.queue_frame = AsyncMock(side_effect=self.queue.append)
        worker.queue_frames = AsyncMock(side_effect=self.queue.extend)
        worker.stop_when_done = AsyncMock()
        worker.wait = AsyncMock()
        self.flow.push_frame = AsyncMock()
        await self.flow.bind(worker, Mock(), Mock(), Mock())
        await self.flow.enter("consent", "connected", "consent")
        self.context = LLMContext()

    async def turn(self, text):
        self.context.add_message({"role": "user", "content": text})
        await self.flow.process_frame(LLMContextFrame(self.context), FrameDirection.DOWNSTREAM)

    async def speculative_turn(self, text):
        draft_context = LLMContext([*self.context.get_messages(), {"role": "user", "content": text}])
        await self.flow.process_frame(LLMContextFrame(draft_context, speculation=True), FrameDirection.DOWNSTREAM)

    async def asyncTearDown(self):
        sent = self.queue + [a.args[0] for a in self.flow.push_frame.await_args_list]
        for frame in sent:
            if isinstance(frame, TTSSpeakFrame):
                self.assertIn(frame.text, CONTROL_LINES.values())
                self.assertTrue(frame.append_to_context)

    def requests(self):
        return [a.args[0].context.get_messages() for a in self.flow.push_frame.await_args_list
                if isinstance(a.args[0], LLMContextFrame)]

    def control_tasks(self):
        return [a.args[0].text for a in self.flow.push_frame.await_args_list
                if isinstance(a.args[0], TTSSpeakFrame)]

    def dialogue(self):
        return self.requests()

    async def test_screening_and_exit_use_only_control_lines_without_sharing_answers(self):
        await self.turn("Peut-être.")
        await self.turn("Nandimi.")
        await self.turn("Je ne sais pas.")
        await self.turn("J'ai 16 ans.")
        self.assertEqual(self.control_tasks(), [CONTROL_LINES[k] for k in
                         ("consent", "confirm_consent", "eligibility", "confirm_eligibility", "closing")])
        self.assertFalse(self.dialogue())
        self.assertFalse(self.log.transcript)
        self.assertEqual(len(self.context.get_messages()), 4)

    async def test_idle_is_a_control_line_never_added_as_caller_speech(self):
        await self.turn("Nandimi. J'ai 29 ans.")
        await self.flow.on_idle()
        self.assertEqual(self.control_tasks()[-1], CONTROL_LINES["idle"])
        self.assertEqual(len(self.flow.turns), 1)
        self.assertEqual(len(self.context.get_messages()), 1)
        await self.flow.on_idle()
        self.assertEqual(self.control_tasks()[-1], CONTROL_LINES["closing"])

    async def test_lingala_age_correction_ends_interview_before_another_question(self):
        await self.turn("Nandimi.")
        await self.turn("Ee, nazali na mbula 29.")
        self.assertEqual(self.flow.stage, "interview")
        count = len(self.dialogue())
        await self.turn("Pardon, nazali na mbula zomi na sambo.")
        self.assertEqual(self.flow.end_reason, "under_18")
        self.assertEqual(self.flow.eligibility, "under_18")
        self.assertEqual(len(self.dialogue()), count)
        self.assertEqual(self.control_tasks()[-1], CONTROL_LINES["closing"])

    async def test_joint_answer_uses_all_nodes_and_requests_goodbye_before_end(self):
        await self.turn("Mbote.")
        self.assertEqual(self.control_tasks(), [CONTROL_LINES['consent']])
        await self.turn("Yo. Nandimi kosolola nayo. Nazali na mibu tukumi bale na mitano.")
        self.assertEqual(self.flow.eligibility, "adult")
        self.assertNotIn(CONTROL_LINES['eligibility'], self.control_tasks())
        await self.turn("La clinique est loin de l'hospital. Je fais confiance aux infirmiers.")
        await self.turn("My sibling had a fever.")
        self.assertEqual(set(self.flow.evidence), {"experiences", "trust", "access"})
        self.assertEqual(len(self.dialogue()), 3)
        self.assertEqual(self.dialogue()[-1], self.context.get_messages())
        self.assertEqual(self.context.get_messages()[-2]["content"],
                         "La clinique est loin de l'hospital. Je fais confiance aux infirmiers.")
        await self.turn("Nalingi kosukisa lisolo awa. Matondi mingi.")
        self.assertEqual([e["to"] for e in self.flow.transitions],
                         ["consent", "eligibility", "interview", "closing"])
        self.assertEqual(self.control_tasks()[-1], CONTROL_LINES['closing'])
        self.flow.worker.stop_when_done.assert_awaited_once()
        self.assertFalse(any(isinstance(frame, LLMRunFrame) for frame in self.queue))
        self.assertEqual(self.flow.end_reason, "caller_requested_stop")

    async def test_underage_and_unconfirmed_never_enter_interview(self):
        await self.turn("Oui.")
        self.assertEqual(self.control_tasks()[-1], CONTROL_LINES['eligibility'])
        await self.turn("My sister is 25.")
        self.assertEqual(self.control_tasks()[-1], CONTROL_LINES['confirm_eligibility'])
        await self.turn("J'ai dix-sept ans.")
        self.assertEqual(self.flow.end_reason, "under_18")
        self.assertNotIn("interview", [e["to"] for e in self.flow.transitions])
        self.assertFalse(self.dialogue())

    async def test_volunteered_answers_reach_model_after_both_checks(self):
        answer = "Nandimi kosolola na yo. J'ai 25 ans. Je fais confiance aux infirmiers, kasi lopitalo ezali mosika."
        await self.turn(answer)
        self.assertEqual(self.flow.stage, "interview")
        self.assertEqual(self.control_tasks(), [CONTROL_LINES["consent"]])
        self.assertEqual(set(self.flow.evidence), {"trust", "access"})
        request = self.flow.push_frame.await_args.args[0]
        self.assertEqual(request.context.get_messages(), [{"role": "user", "content": answer}])
        self.assertEqual(request.context.get_messages()[-1]["content"], answer)

    async def test_volunteered_answer_waits_for_separate_eligibility_confirmation(self):
        await self.turn("Nandimi kosolola na yo. Je fais confiance aux infirmiers.")
        self.assertFalse(self.dialogue())
        self.assertEqual(self.flow.evidence, {})
        await self.turn("Oui.")
        self.assertEqual(self.flow.stage, "interview")
        self.assertEqual(self.control_tasks(), [CONTROL_LINES["consent"], CONTROL_LINES["eligibility"]])
        self.assertEqual(self.flow.evidence["trust"][0]["caller_turn"], 1)
        self.assertEqual(len(self.dialogue()), 1)

    async def test_draft_preserves_raw_speech_and_keeps_tags_out_of_generation(self):
        await self.turn("Yes, I am 25.")
        answer = "Na banga ka mangwelete. Ce qui me retient ? Ezali kozanga ntango."
        await self.speculative_turn(answer)
        draft = self.flow.push_frame.await_args.args[0]
        self.assertTrue(draft.speculation)
        self.assertEqual(self.flow.evidence, {})
        await self.flow.process_frame(UserStoppedSpeakingFrame(), FrameDirection.DOWNSTREAM)
        await self.turn(answer)
        self.assertEqual(self.flow.evidence["access"], [{"caller_turn": 2, "text": answer}])
        self.assertEqual(self.flow.evidence["perceptions"], [{"caller_turn": 2, "text": answer}])
        self.assertEqual(draft.context.get_messages(), self.context.get_messages())
        self.assertEqual(draft.context.get_messages()[-1]["content"], answer)
        self.assertEqual(self.context.get_messages()[-1]["content"], answer)
        self.assertEqual(self.flow.prefetch_events[-1]["outcome"], "used")

    async def test_contrastive_answers_keep_travel_and_revised_trust_in_context(self):
        await self.turn("Yes, I am 25.")
        early = "Je fais confiance aux infirmiers. Kasi nasengeli kozwa ba bus mibale."
        correction = "Te, liboso natyelaki ba infirmiers motema. Mais maintenant, je ne leur fais plus confiance."
        await self.turn(early)
        await self.turn(correction)
        self.assertEqual(self.flow.evidence["access"], [{"caller_turn": 2, "text": early}])
        self.assertEqual([r["text"] for r in self.flow.evidence["trust"]], [early, correction])
        context = self.flow.push_frame.await_args.args[0].context.get_messages()
        self.assertEqual(context[-2]["content"], early)
        self.assertEqual(context, self.context.get_messages())
        self.assertEqual(context[-1]["content"], correction)

    async def test_gemini_receives_follow_up_policy_separately_from_caller_words(self):
        await self.turn("Yes, I am 25.")
        answer = "Je fais confiance aux infirmiers. Kasi nasengeli kozwa ba bus mibale."
        await self.turn(answer)
        reduced = self.flow.push_frame.await_args.args[0].context
        instruction = interview_system_prompt(self.flow.cfg)
        invocation = await GeminiLLMAdapter().get_llm_invocation_params(
            reduced, system_instruction=instruction,
        )
        self.assertEqual(invocation["system_instruction"], instruction)
        caller_text = [part.text for message in invocation["messages"] for part in message.parts]
        self.assertEqual(caller_text, ["Yes, I am 25.", answer])
        self.assertEqual(len(self.context.get_messages()), 2)

    async def test_corrections_and_trips_reach_the_same_model_with_full_history(self):
        await self.turn("Yes, I am 25.")
        for text in ["J'ai eu de la fièvre.",
                     "Te, ezali ngai te. C'était mon oncle qui avait de la fièvre.",
                     "Non, c'était ma cousine qui avait de la fièvre.",
                     "Je dois prendre un taxi pour me rendre à la clinique.",
                     "Nasengeli kozwa ba bus mibale mpo na kokende na centre de santé."]:
            self.flow.push_frame.reset_mock()
            await self.turn(text)
            self.assertEqual(self.requests(), [self.context.get_messages()])
        self.assertEqual([row["caller_turn"] for row in self.flow.evidence["experiences"]], [2, 3, 4])

    async def test_unconfirmed_plan_and_correction_stay_distinct_in_a_long_interview(self):
        await self.turn("Nandimi. J'ai 25 ans.")
        earlier = [
            ("Nini esalemaki?", "Je passerai jeudi si le bureau ouvre."),
            ("Okokende na nani?", "Te, c'est ma sœur qui compte passer, pas moi."),
            ("Oyoki yango wapi?", "Na radio. Nalingi nakende te."),
            ("Message elobaki nini?", "Bazali na réunion na marché."),
            ("Mokolo nini?", "Après le travail vendredi."),
        ]
        for question, answer in earlier:
            self.context.add_message({"role": "assistant", "content": question})
            await self.turn(answer)
        self.context.add_message({"role": "assistant", "content": "Nini etikali?"})
        last = "Qui a dit qu'elle passerait jeudi ?"
        self.flow.push_frame.reset_mock()
        await self.turn(last)
        self.assertEqual(len(self.requests()), 1)
        history, question, answer = self.requests()[0]
        stored = json.loads(history["content"].split("\n", 1)[1])
        for q, a in earlier:
            self.assertIn({"caller": a}, stored)
            self.assertIn({"interviewer": q}, stored)
        self.assertEqual(question["content"], "Nini etikali?")
        self.assertEqual(answer["content"], last)
        self.assertEqual(self.flow.turns[-1]["text"], last)

    async def test_trip_details_eligible_for_the_same_draft_as_other_answers(self):
        await self.turn("Yes, I am 25.")
        text = "Je dois prendre un taxi pour me rendre à la clinique."
        self.flow.push_frame.reset_mock()
        await self.speculative_turn(text)
        self.assertTrue(self.flow.push_frame.await_args.args[0].speculation)
        await self.flow.process_frame(UserStoppedSpeakingFrame(), FrameDirection.DOWNSTREAM)
        await self.turn(text)
        self.assertEqual(len(self.dialogue()), 1)
        self.assertEqual(self.dialogue()[0][-1]["content"], text)
        self.assertEqual(self.flow.prefetch_events[-1]["outcome"], "used")

    async def test_returning_to_access_preserves_the_route_and_the_prior_question(self):
        await self.turn("Nandimi. J'ai 25 ans.")
        route = "Je dois prendre deux bus pour aller à la clinique."
        await self.turn(route)
        question = "Obongisaka ndenge nini mobembo wana?"
        self.context.add_message({"role": "assistant", "content": question})
        await self.turn("Je pars le matin avant le travail.")
        await self.turn("Natyelaka ba infirmiers motema, mais la clinique est loin.")
        request = self.flow.push_frame.await_args.args[0]
        wire = await GeminiLLMAdapter().get_llm_invocation_params(request.context)
        history = [(m.role, part.text) for m in wire["messages"] for part in m.parts]
        self.assertIn(("user", route), history)
        self.assertIn(("model", question), history)
        self.assertIn(("user", "Je pars le matin avant le travail."), history)
        self.assertEqual(history.count(("model", question)), 1)

    async def test_unanswered_questions_remain_in_model_history_without_becoming_evidence(self):
        await self.turn("Nandimi. J'ai 25 ans.")
        await self.turn("Na centre, moto moko aboyaki koyoka ngai.")
        question = "Nani azalaki kuna?"
        self.context.add_message({"role": "assistant", "content": question})
        reply = "Je préfère ne pas le dire. Nalingi koloba mpo na ndenge bayambaki ngai."
        await self.turn(reply)
        request = self.flow.push_frame.await_args.args[0]
        self.assertEqual(request.context.get_messages()[-2:], [
            {"role": "assistant", "content": question}, {"role": "user", "content": reply},
        ])
        self.assertNotIn(question, [turn["text"] for turn in self.flow.turns])
        self.assertNotIn(question, [r["text"] for rows in self.flow.evidence.values() for r in rows])

    async def test_interrupted_draft_cannot_override_a_correction_about_an_experience(self):
        await self.turn("Nandimi. J'ai 25 ans.")
        await self.turn("J'ai eu de la fièvre.")
        self.context.add_message({"role": "assistant", "content": "Nini esalemaki?"})
        self.flow.push_frame.reset_mock()
        await self.speculative_turn("Ezali ngai.")
        await self.flow.process_frame(UserStoppedSpeakingFrame(), FrameDirection.DOWNSTREAM)
        await self.turn("Te, ezali ngai te. C'était ma tante qui avait de la fièvre.")
        frames = [a.args[0] for a in self.flow.push_frame.await_args_list]
        self.assertTrue(frames[0].speculation)
        self.assertIsInstance(frames[1], UserTurnResponseCancelFrame)
        self.assertIsInstance(frames[2], UserStoppedSpeakingFrame)
        self.assertIsNone(self.flow.draft)
        self.assertIsInstance(frames[3], LLMContextFrame)
        self.assertEqual(frames[3].context.get_messages()[-1]["content"], self.flow.turns[-1]["text"])
        self.assertNotIn("Ezali ngai.", [turn["text"] for turn in self.flow.turns])

    async def test_withdrawal_in_french_prevents_advancing_after_lingala_consent(self):
        await self.turn("Nandimi kosolola na yo mais je n'accepte pas.")
        self.assertEqual([e["to"] for e in self.flow.transitions], ["consent", "closing"])
        self.assertEqual(self.flow.end_reason, "consent_declined")
        self.assertFalse(self.dialogue())

    async def test_bilingual_withdrawal_cannot_open_interview(self):
        await self.turn("Nandimi, mais je ne veux pas participer. J'ai 25 ans.")
        self.assertEqual(self.flow.consent, "declined")
        self.assertEqual(self.flow.stage, "closing")
        self.assertFalse(self.dialogue())

    async def test_future_age_cannot_bypass_screening(self):
        await self.turn("Nandimi. J'ai 18 ans demain.")
        self.assertEqual(self.flow.stage, "eligibility")
        await self.turn("J'ai dix-huit ans demain.")
        self.assertEqual(self.flow.stage, "eligibility")
        await self.turn("Je ne sais pas.")
        self.assertEqual(self.flow.end_reason, "eligibility_unconfirmed")
        self.assertFalse(self.dialogue())

    async def test_stop_at_eligibility(self):
        await self.turn("Nandimi.")
        await self.turn("Arrêtez, s'il vous plaît.")
        self.assertEqual(self.flow.end_reason, "caller_requested_stop")
        self.assertEqual(self.control_tasks()[-1], CONTROL_LINES["closing"])
        self.assertFalse(self.dialogue())

    async def test_stop_cannot_start_a_draft_or_reenter_the_interview(self):
        await self.turn("Oui. J'ai 25 ans.")
        self.flow.push_frame.reset_mock()
        await self.speculative_turn("Stop.")
        await self.turn("Stop.")
        await self.turn("Encore une question.")
        self.assertEqual(self.flow.end_reason, "caller_requested_stop")
        self.assertEqual(self.control_tasks().count(CONTROL_LINES["closing"]), 1)
        self.assertFalse(self.dialogue())

    async def test_withdrawal_during_interview_revokes_permission(self):
        await self.turn("Oui. J'ai 25 ans.")
        self.flow.push_frame.reset_mock()
        await self.turn("Je ne veux plus continuer.")
        self.assertEqual(self.flow.consent, "withdrawn")
        self.assertEqual(self.flow.stage, "closing")
        self.assertFalse(self.dialogue())

    async def test_late_age_correction_ends_participation_but_an_ordinary_no_does_not(self):
        await self.turn("Oui. J'ai 25 ans.")
        await self.turn("Non.")
        self.assertEqual(self.flow.stage, "interview")
        self.flow.push_frame.reset_mock()
        await self.speculative_turn("Pardon, j'ai 17 ans.")
        await self.turn("Pardon, j'ai 17 ans.")
        self.assertEqual(self.flow.end_reason, "under_18")
        self.assertEqual(self.flow.eligibility, "under_18")
        self.assertFalse(self.dialogue())

    async def assert_no_research_record(self):
        self.log.call_id, self.log.latency, self.log.interrupted_after = "screening", [], []
        client = AsyncMock()
        with TemporaryDirectory() as tmp:
            record = await save_record(self.flow, client, Path(tmp))
        self.assertFalse(record["transcript"] or record["caller_turns"] or record["topic_evidence"])
        self.assertEqual(record["interview_summary"]["reason"], "screening_or_withdrawal")
        client.aio.models.generate_content.assert_not_awaited()

    async def test_competing_consent_and_age_never_start_research(self):
        await self.turn("Oui, mais finalement non. J'ai 25 ans.")
        self.assertEqual(self.flow.end_reason, "consent_declined")
        self.assertFalse(self.dialogue())
        await self.assert_no_research_record()

    async def test_conditional_yes_with_age_needs_fresh_consent(self):
        await self.turn("Oui, à condition de rester anonyme. J'ai 25 ans.")
        self.assertEqual(self.flow.stage, "consent")
        self.assertEqual(self.control_tasks()[-1], CONTROL_LINES["confirm_consent"])
        await self.turn("Nandimi, uniquement si c'est anonyme.")
        self.assertEqual(self.flow.end_reason, "consent_unconfirmed")
        self.assertFalse(self.dialogue())
        await self.assert_no_research_record()

    async def test_qualified_withdrawal_overrides_polite_stop_and_suppresses_history(self):
        await self.turn("Oui, j'ai 25 ans.")
        await self.turn("Le centre est loin.")
        self.log.transcript.append({"speaker": "caller", "text": "Le centre est loin."})
        self.flow.push_frame.reset_mock()
        text = "Pouvez-vous terminer l’entretien ? Je retire mon consentement à cette étude."
        await self.speculative_turn(text)
        await self.turn(text)
        self.assertEqual(self.flow.end_reason, "consent_withdrawn")
        self.assertFalse(self.dialogue())
        await self.assert_no_research_record()

    async def test_corrected_age_at_screening_waits_for_confirmation(self):
        await self.turn("Oui, j'ai 18 ans. Pardon, j'en ai 17.")
        self.assertEqual(self.flow.stage, "eligibility")
        self.assertEqual(self.flow.eligibility, "unconfirmed")
        self.assertFalse(self.dialogue())
        await self.assert_no_research_record()
        await self.turn("Non.")
        self.assertEqual(self.flow.end_reason, "under_18")
        await self.assert_no_research_record()

    async def test_late_present_age_ends_call_before_drafting(self):
        await self.turn("Oui, j'ai 25 ans.")
        await self.turn("Le centre est loin.")
        self.flow.push_frame.reset_mock()
        text = "En fait, j'ai 17 ans aujourd'hui."
        await self.speculative_turn(text)
        await self.turn(text)
        self.assertEqual(self.flow.end_reason, "under_18")
        self.assertFalse(self.dialogue())
        await self.assert_no_research_record()

    async def test_polite_question_ends_without_revoking_prior_answers(self):
        await self.turn("Oui, j'ai 25 ans.")
        await self.turn("Le centre est loin.")
        self.flow.push_frame.reset_mock()
        text = "Pouvez-vous arrêter l’entretien, s’il vous plaît ?"
        await self.speculative_turn(text)
        await self.turn(text)
        self.assertEqual(self.flow.end_reason, "caller_requested_stop")
        self.assertFalse(self.dialogue())
        self.assertIn("access", self.flow.evidence)

    async def test_pending_age_cannot_pass_on_volunteered_future_age(self):
        await self.turn("Nandimi. J’ai 18 ans, dans deux jours.")
        self.assertEqual(self.flow.stage, "eligibility")
        await self.turn("J’ai 18 ans, enfin 17.")
        self.assertEqual(self.control_tasks()[-1], CONTROL_LINES["confirm_eligibility"])
        await self.turn("Je n'ai que 17 ans.")
        self.assertEqual(self.flow.end_reason, "under_18")
        await self.assert_no_research_record()

    async def test_withdrawal_cancels_pending_work_and_suppresses_saved_answers(self):
        await self.turn("Nandimi. J’ai 25 ans.")
        await self.turn("J’ai confiance dans les infirmiers.")
        self.flow.push_frame.reset_mock()
        await self.speculative_turn("Je souhaite retirer mon consentement.")
        self.assertFalse(self.dialogue())
        await self.speculative_turn("Je souhaite")
        await self.flow.process_frame(UserStoppedSpeakingFrame(), FrameDirection.DOWNSTREAM)
        await self.turn("Je souhaite retirer mon consentement.")
        self.assertEqual(self.flow.end_reason, "consent_withdrawn")
        self.assertIsInstance(self.flow.push_frame.await_args_list[1].args[0], UserTurnResponseCancelFrame)
        self.assertEqual(self.control_tasks().count(CONTROL_LINES["closing"]), 1)
        await self.assert_no_research_record()

    async def test_age_correction_without_comma_stops_before_generation(self):
        await self.turn("Nandimi. J'ai 25 ans.")
        await self.turn("Mon frère a 16 ans.")
        self.assertEqual(self.flow.stage, "interview")
        self.flow.push_frame.reset_mock()
        await self.speculative_turn("En fait j’ai 17 ans.")
        await self.turn("En fait j’ai 17 ans.")
        self.assertFalse(self.dialogue())
        self.assertEqual(self.flow.end_reason, "under_18")
        await self.assert_no_research_record()

    async def test_polite_finish_keeps_consent_and_previous_answers(self):
        await self.turn("Nandimi. J'ai 25 ans.")
        await self.turn("J’ai eu de la fièvre.")
        await self.turn("Je voudrais arrêter l'entretien.")
        self.assertEqual(self.flow.end_reason, "caller_requested_stop")
        self.assertEqual(self.flow.consent, "granted")
        self.assertEqual(self.flow.eligibility, "adult")
        self.assertIn("experiences", self.flow.evidence)

    async def test_late_conflict_pauses_before_draft_and_resumes_without_restart(self):
        await self.turn("Nandimi. J'ai 25 ans.")
        await self.turn("J'ai eu de la fièvre.")
        started = self.flow.interview_started
        self.flow.push_frame.reset_mock()
        correction = "Pardon, j'ai 18 ans, enfin 17."
        await self.speculative_turn(correction)
        await self.turn(correction)
        self.assertFalse(self.dialogue())
        self.assertEqual(self.flow.stage, "eligibility")
        self.assertEqual(self.flow.eligibility, "unconfirmed")
        self.assertEqual(self.control_tasks()[-1], CONTROL_LINES["confirm_eligibility"])
        await self.assert_no_research_record()
        await self.turn("Oui, j'ai 18 ans.")
        self.assertEqual(self.flow.stage, "interview")
        self.assertEqual(self.flow.interview_started, started)
        self.assertEqual(self.dialogue()[0], self.context.get_messages())
        self.assertEqual(len(self.flow.evidence["experiences"]), 1)

    async def test_conflicting_age_does_not_override_an_exit_request(self):
        await self.turn("Nandimi. J'ai 25 ans.")
        await self.turn("J'ai 18 ans, enfin 17. Arrêtez.")
        self.assertEqual(self.flow.stage, "closing")
        self.assertEqual(self.flow.eligibility, "unconfirmed")
        await self.assert_no_research_record()

    async def test_withdrawal_has_priority_over_an_ordinary_finish(self):
        await self.turn("Nandimi. J'ai 25 ans.")
        await self.turn("Arrêtez l'entretien et je veux retirer mon consentement.")
        self.assertEqual(self.flow.end_reason, "consent_withdrawn")
        await self.assert_no_research_record()

    async def test_target_ends_on_completed_turn(self):
        await self.turn("Yes, I am 25.")
        self.flow.interview_started -= 61
        await self.turn("I am worried about side effects.")
        self.assertIn("perceptions", self.flow.evidence)
        self.assertEqual(self.flow.end_reason, "time_target")

    async def test_idle_consent_prompts_once_then_ends(self):
        await self.flow.on_idle()
        self.assertEqual(self.control_tasks()[-1], CONTROL_LINES['confirm_consent'])
        await self.flow.on_idle()
        self.assertEqual(self.flow.end_reason, "consent_unconfirmed")

    async def test_prefetch_waits_for_the_committed_turn_and_reuses_its_only_draft(self):
        await self.speculative_turn("Yes, I am 25.")
        self.assertFalse(self.dialogue())
        await self.turn("Yes, I am 25.")
        self.flow.push_frame.reset_mock()
        text = "Nazwaki fièvre te. Ezalaki mon frère."
        await self.speculative_turn(text)
        self.assertTrue(self.flow.push_frame.await_args.args[0].speculation)
        self.assertEqual(len(self.flow.turns), 1)
        turn_end = UserStoppedSpeakingFrame()
        await self.flow.process_frame(turn_end, FrameDirection.DOWNSTREAM)
        self.assertEqual(self.flow.push_frame.await_count, 1)
        await self.turn(text)
        self.assertEqual(self.flow.push_frame.await_count, 2)
        self.assertIs(self.flow.push_frame.await_args.args[0], turn_end)
        self.assertEqual(self.flow.prefetch_events[-1]["outcome"], "used")

    async def release_draft(self):
        await self.turn("Nandimi. J'ai 25 ans.")
        self.flow.push_frame.reset_mock()
        text = "C'était mon frère qui avait rendez-vous."
        await self.speculative_turn(text)
        context = self.flow.push_frame.await_args.args[0].context
        await self.flow.process_frame(UserStoppedSpeakingFrame(), FrameDirection.DOWNSTREAM)
        await self.turn(text)
        self.assertIsNotNone(self.flow.reply_watch)
        return context

    async def test_silent_draft_reissued_once_with_identical_committed_context(self):
        context = await self.release_draft()
        self.flow.cancel_watch()
        event = self.flow.prefetch_events[-1]
        self.flow.reply_watch = asyncio.create_task(self.flow.watch_release(context, event, timeout=0))
        await self.flow.reply_watch
        sent = [c.args[0] for c in self.flow.push_frame.await_args_list]
        self.assertIsInstance(sent[-2], InterruptionFrame)
        self.assertTrue(sent[-2].metadata["draft_recovery"])
        self.assertFalse(sent[-1].speculation)
        self.assertEqual(sent[-1].context.get_messages(), sent[0].context.get_messages())
        self.assertEqual(len(self.requests()), 2)
        self.assertTrue(event["reissued"])
        self.assertIsNone(self.flow.reply_watch)

    async def test_reply_watch_disarms_on_first_token_or_a_finished_empty_response(self):
        await self.release_draft()
        await self.flow.observe_reply(None, LLMFullResponseStartFrame())
        self.assertTrue(self.flow.prefetch_events[-1]["reply_started"])
        await self.flow.observe_reply(None, LLMTextFrame("Na"))
        self.assertIsNone(self.flow.reply_watch)
        self.assertTrue(self.flow.prefetch_events[-1]["reply_text"])
        await self.release_draft()
        await self.flow.observe_reply(None, LLMFullResponseEndFrame())
        self.assertIsNone(self.flow.reply_watch)
        self.assertFalse(self.flow.prefetch_events[-1]["reply_text"])

    async def test_speech_cancels_the_recovery_before_a_correction_is_transcribed(self):
        await self.release_draft()
        await self.flow.process_frame(VADUserStartedSpeakingFrame(), FrameDirection.DOWNSTREAM)
        self.assertIsNone(self.flow.reply_watch)
        self.assertEqual(len(self.requests()), 1)

    async def test_withdrawal_invalidates_pending_recovery(self):
        await self.release_draft()
        await self.turn("Je retire mon consentement.")
        self.assertIsNone(self.flow.reply_watch)
        self.assertEqual(self.flow.consent, "withdrawn")
        self.assertEqual(len(self.requests()), 1)

    async def test_prefetch_with_changed_negation_is_discarded_before_end_frame_and_fresh_inference(self):
        await self.turn("Yes, I am 25.")
        self.flow.push_frame.reset_mock()
        await self.speculative_turn("Nazwaki fièvre.")
        await self.flow.process_frame(UserStoppedSpeakingFrame(), FrameDirection.DOWNSTREAM)
        await self.turn("Nazwaki fièvre te. Ezalaki mon frère.")
        sent = [call.args[0] for call in self.flow.push_frame.await_args_list]
        self.assertIsInstance(sent[1], UserTurnResponseCancelFrame)
        self.assertIsInstance(sent[2], UserStoppedSpeakingFrame)
        self.assertFalse(sent[3].speculation)
        self.assertEqual(sent[3].context.get_messages()[-1]["content"], "Nazwaki fièvre te. Ezalaki mon frère.")

    async def test_resuming_speech_withdraws_a_draft(self):
        await self.turn("Yes, I am 25.")
        await self.speculative_turn("Je fais confiance aux infirmiers.")
        await self.flow.process_frame(InterruptionFrame(), FrameDirection.DOWNSTREAM)
        await self.turn("Je fais confiance aux infirmiers, mais lopitalo ezali mosika.")
        self.assertEqual(self.flow.prefetch_events[-1]["outcome"], "withdrawn")
        self.assertFalse(self.flow.push_frame.await_args.args[0].speculation)

    async def test_replacement_draft_requires_the_resumed_caller_context(self):
        await self.turn("Yes, I am 25.")
        await self.speculative_turn("Nazwaki taxi.")
        await self.flow.process_frame(InterruptionFrame(), FrameDirection.DOWNSTREAM)
        revised = "Nazwaki taxi. Pardon, c'était le bus."
        await self.speculative_turn(revised)
        await self.flow.process_frame(UserStoppedSpeakingFrame(), FrameDirection.DOWNSTREAM)
        await self.turn(revised)
        self.assertEqual([e["outcome"] for e in self.flow.prefetch_events], ["withdrawn", "used"])
        self.assertEqual(self.dialogue()[-1][-1]["content"], revised)
        self.assertEqual(self.flow.turns[-1]["text"], revised)

    async def test_two_resumptions_then_a_correction_release_only_the_final_answer(self):
        await self.turn("Nandimi. J'ai 31 ans.")
        self.flow.push_frame.reset_mock()
        for words in ("Nazalaki wana.", "Nazalaki wana. Pardon, ngai te."):
            await self.speculative_turn(words)
            await self.flow.process_frame(InterruptionFrame(), FrameDirection.DOWNSTREAM)
        final = "Nazalaki wana. Pardon, ngai te. C'était ma voisine."
        await self.speculative_turn(final)
        await self.flow.process_frame(UserStoppedSpeakingFrame(), FrameDirection.DOWNSTREAM)
        await self.turn(final)
        self.assertEqual([e["outcome"] for e in self.flow.prefetch_events],
                         ["withdrawn", "withdrawn", "used"])
        self.assertEqual(len(self.flow.turns), 2)
        self.assertEqual(self.flow.turns[-1]["text"], final)
        self.assertIsInstance(self.flow.push_frame.await_args.args[0], UserStoppedSpeakingFrame)
        self.assertEqual(len(self.requests()), 3)

    async def test_committed_stop_request_cancels_draft_before_goodbye(self):
        await self.turn("Yes, I am 25.")
        self.flow.push_frame.reset_mock()
        await self.speculative_turn("Nalingi koyebisa yo likambo.")
        await self.flow.process_frame(UserStoppedSpeakingFrame(), FrameDirection.DOWNSTREAM)
        await self.turn("Nalingi kosukisa lisolo awa.")
        self.assertEqual(self.flow.end_reason, "caller_requested_stop")
        self.assertIsInstance(self.flow.push_frame.await_args_list[1].args[0], UserTurnResponseCancelFrame)
        self.assertEqual(self.flow.push_frame.await_count, 4)
        self.assertEqual(self.control_tasks(), [CONTROL_LINES["closing"]])


if __name__ == "__main__":
    unittest.main()
