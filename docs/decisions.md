# Interview design decisions

[Back to design choices](../README.md#design-choices) · [Interviewer experiments](evaluation.md#interviewer-comparison) · [Both sample calls](../README.md#sample-calls) · [Longer call transcript](../examples/current/transcript.md)

I wanted the caller to steer the conversation and the application to enforce the rules for participation. The [README](../README.md#design-choices) groups these decisions by topic.

I used synthetic interviews unless I mention human recordings. The English translations are approximate. I could check whether the software acted on a correction, but I couldn’t judge the naturalness of the Lingala without a fluent reviewer.

## Separate speech recognition, interviewing and synthesis

I chose a cascade over a single speech-to-speech model because I wanted control over the interview and the freedom to change one model at a time. I liked how the ElevenLabs voice sounded. I could keep that voice while comparing Scribe and Gemini Transcribe on identical recordings, then compare Gemini and Gemma on identical transcripts.

The transcript gives my code a place to decide whether to ask a question at all. For example, the same “yes” means something different during consent and during the age check. The application can make that decision before asking Gemini to write anything.

Choosing [Pipecat Flows](https://docs.pipecat.ai/pipecat/flows/introduction) later reinforced that choice. Flows needs a text model with function calling so it can update the conversation and tools as the interview changes stages. With Gemini Live or OpenAI Realtime I would have needed another way to manage those stages.

**Trade-off** · Speech recognition and synthesis each add a step, and Gemini reads words without hearing the caller’s tone. I didn’t run a matched speech-to-speech comparison, so I can’t put a number on the latency difference.

[Pipecat pipeline](../app/bot.py) · [Interview rules](../app/interview_flow.py) · [Model settings](../app/services.py)

## ElevenLabs Scribe v3 Live for Lingala and French

I compared two Scribe configurations with Gemini Transcribe. I kept Scribe v3 Live with Lingala as the primary language, French and English as hints, and vocabulary from the interview. The same recognizer listens through a language switch. The application uses the whole transcript even if the language label looks wrong.

I cared about both the wait for final text and what happened when someone wanted to stop. I replayed the same request to finish in two voices. The exit rule caught both Scribe transcripts and missed both Gemini transcripts. That result influenced my choice, though two recordings are too few to establish which recognizer handles requests to stop more reliably.

**Trade-off** · Gemini made fewer word errors on the synthetic sentences that switched languages. Scribe returned final text sooner across the full set and made fewer errors on the human recordings.

I streamed the same 58 clips once per configuration. The 28 synthetic answers concerned vaccination. The 30 human recordings came from WAXAL (20) and FLEURS (10) and covered other topics. I kept the two groups separate when comparing word errors.

| Recognition setup | Word errors on 13 synthetic clips switching mid-sentence | Word errors on 30 human clips | Median wait for final text across all 58 |
| --- | ---: | ---: | ---: |
| Scribe v3 Live | 15.8% | 25.6% | 323 ms |
| Scribe with multilingual mode requested | 18.4% | 26.4% | 325 ms |
| Gemini Transcribe Live | 4.4% | 28.5% | 484 ms |

I measured the wait from the end-of-speech signal to final text. It excludes the caller’s pause and the reply. Word error rate counts missing, extra and substituted words divided by the reference word count. I ignored punctuation, case and accents, and normalized the numbers 10 and 25. The synthetic reference is the script, so a mispronounced word can count against the recognizer.

To try Gemini, set `STT_PROVIDER=gemini` and `STT_MODEL=gemini-transcribe-live-1` together.

[Replay instructions](harness.md#french-and-lingala-in-one-sentence) · [Recognition probe](../scripts/probe_code_switching.py)

## Choosing the live interviewer

I chose Gemini 3.1 Flash-Lite for the Docker setup after timing the first usable sentence on the Developer API. The same 16 fictional conversation histories went to 3.5 and 3.1 with the same revised prompt. The median fell from 1,418 to 736 ms. This mattered because Bill often has a draft ready while the caller finishes a thought. If the first sentence takes longer than the remaining pause, the caller hears the extra wait.

I checked quality separately. With the revised prompt the first reviewer marked 39 of 60 adaptive follow-ups useful for each model. The second marked 38 for 3.5 and 45 for 3.1. The [review](follow-up-review.md) includes new conversations, correction tests, measured voice latency and remaining mistakes. The [current call](../examples/current/transcript.md) shows the result when speech recognition also matters.

**Trade-off** · The first reviewer found five unsupported premises with 3.1 against one with 3.5 on the 16 fixed histories. Both models can ask about a decision the caller hasn’t made. Endpoint choice matters too. The earlier 3.5 setup on Vertex in Mumbai produced sentences more quickly than 3.1 on global Vertex. I optimized for the two-key setup.

### Earlier comparison with hosted Gemma

In an earlier round I kept Gemini 3.5 Flash-Lite because I gave more weight to respecting a refusal than to average scores. Hosted Gemma 4 31B was faster and often scored better. I went back to the actual questions to see what those scores missed.

In one longer simulation the caller said “je garde sa question pour moi” (I’m keeping their question to myself). Here’s what each interviewer asked next, translated into English.

| Interviewer | Next question | What happened |
| --- | --- | --- |
| Hosted Gemma | “What was that person’s question?” | The caller had to refuse again. Both Gemma variants with extra guidance also asked for the private detail. |
| Gemini | “How did that conversation stay in your mind?” | The caller volunteered that people sitting nearby could hear. Privacy emerged as a concern. |

The refusal was in the latest answer. A longer memory wouldn’t have supplied any missing information. One exchange can’t establish a general advantage for Gemini, but asking again after a refusal was a serious enough problem in a voluntary interview to influence my choice.

**Trade-off** · In a separate test on [12 matched prompts](evaluation.md#model-selection), hosted Gemma answered five of six direct recall questions correctly and Gemini answered three. The other six prompts asked for follow-ups. Across all 12, the median wait for a complete sentence was 331 ms for Gemma and 528 ms for Gemini. Those timings include the difference between Sarvam hosting Gemma and Vertex AI hosting Gemini. They exclude speech recognition, synthesis and playback.

An empty Gemini completion once left the caller waiting in silence. The adapter retries an empty completion once. It avoids restarting a partly spoken reply, a blocked response or a canceled turn.

[Longer interviews and reviewer scores](evaluation.md#did-the-next-question-uncover-anything-new) · [Live settings](../app/services.py) · [Streaming tests](../tests/test_verification.py)

## Minimal thinking for live replies

I chose `minimal` to get the first usable sentence ready for speech synthesis sooner. I replayed the same 18 conversation histories with 3.5 Flash-Lite, changing only its thinking level. I carried this setting over to 3.1. The size of the effect on 3.1 is unmeasured.

| Thinking level | Median time to a usable sentence | Useful replies out of 18 |
| --- | ---: | ---: |
| `minimal` | 497 ms | 8 |
| `low` | 2,148 ms | 11 |

**Trade-off** · With `low`, the automated reviewer judged three more replies useful. The median sentence took 1.65 seconds longer. This was a text replay. The difference a caller would hear also depends on how much generation overlaps with their pause.

I tried more reasoning because in an earlier correction replay, the caller said it was their aunt and some replies changed the relationship. Extra reasoning helped on some attempts and still missed the correction on others.

[Results on the same 18 histories](evaluation.md#which-changes-helped-on-identical-conversations) · [Reviewer criteria](evaluation.md#how-i-compared-interviewers) · [Model settings](../app/services.py)

## ElevenLabs Dialogue for live speech

I wanted to generate each new question in Lingala with Eleven v4 Turbo’s explicit language setting (`ln`). Pipecat 1.19.0’s standard ElevenLabs text-to-speech WebSocket can’t serve v4. I chose the Dialogue WebSocket (`ElevenLabsDialogueTTSService`) even though only one interviewer speaks.

I listened to Roger, Brian and Bill reading the same opening and follow-up. I picked Bill because I could easily distinguish him from Jessica, the prerecorded caller. I also ran the lines through two recognizers. They disagreed on some words, and Bill didn’t have the fewest transcription errors on the opening. That check helped me identify words to review. It couldn’t tell me whose accent sounded most natural.

In the [longer call](../examples/current/transcript.md) and the bundled harness, Bill interviews Jessica. In the [short recording](../examples/short/transcript.md), Jessica interviews Bill. Both sets of caller clips used `eleven_v3`. Changing `TTS_VOICE_ID` changes the live interviewer and leaves the caller recordings intact.

**Trade-off** · Reproducing the live voice requires Dialogue access. I kept `TTS_PROVIDER=elevenlabs_http` as a manual fallback. It needs a compatible model and voice, and I haven’t verified equivalent sound or latency.

[Voice settings](../app/services.py) · [Caller recording metadata](../fixtures/audio/sample_concern.json) · [How to listen for errors](follow-up-review.md#listen-for-three-moments)

## Pipecat Flows with explicit participation rules

I considered putting screening in the prompt or building a small state machine myself. The first option would leave participation decisions to the model. The second would still need code to connect stage changes, speech and conversation history to the live Pipecat session.

I chose Pipecat Flows to track the active stage. My `InterviewFlow` processor applies the rules in Python before passing a completed answer to Gemini. It checks for withdrawal and age corrections first. I turned off automatic replies on stage entry so the caller hears only the question the application selects.

For example, “Yes” confirms consent and leads to the age question. “Yes, I’m 25” clears both checks. Both transitions appear in the record and only the first research question plays. I can test those outcomes without asking a model to interpret the rules.

| Stage | What the caller experiences |
| --- | --- |
| Consent | The interviewer explains the topic and the right to skip a question or stop, then asks for consent. |
| Eligibility | A clear current age volunteered with consent counts. Otherwise the interviewer asks whether the caller is 18 or older. |
| Interview | Only after both checks pass does Gemini ask a research question. A later age correction can reopen screening or end the call. |
| Closing | The interviewer thanks the caller. The connection stays open while the goodbye plays. |

An unclear screening answer gets one clarification. If the agent still can’t confirm participation, it closes the call.

**Trade-off** · I have to maintain the rules in both languages. One integration test caught a missing word for age that the interviewer used in its own Lingala question. After revising the rules, exact age matches rose from 24 to 60 on 60 constructed statements. Detection of corrections to under 18 rose from 9 to 18 out of 18. These checks start from text, so they miss recognition errors.

[Stage transitions and exact wording](../app/interview_flow.py) · [Screening rules](../app/interview.py) · [Mixed answers and age corrections](../tests/test_interview_flow.py)

### Ending the call

I tested “Je voudrais arrêter l’entretien” (I’d like to end the interview) and “Je retire mon consentement” (I withdraw my consent). Both end the call. The difference is what gets saved. After an ordinary finish, an eligible caller’s answers remain in the server record. On withdrawal, the agent cancels any pending question, says goodbye, omits research text from that record and skips the summary. Timing and an end reason remain.

I replayed 65 synthetic screening and exit cases with simulated providers. I checked the next stage, whether a question could be generated and what reached the saved JSON. The first version passed 36 cases. A revision passed 64, with one polite request to finish still missed. The current rules pass all 65. Of 29 cases requiring refusal, withdrawal or underage closure, 14 originally retained research content. All 29 now omit it.

The wording matters. Adding “à cette étude” to “Je retire mon consentement” used to let the interview continue. The rule now checks what the caller is withdrawing from, so withdrawing consent to vaccination alone does not end the interview. A conditional yes prompts another consent check. Conflicting ages require confirmation, even if the first age was 18. These text checks can still miss unfamiliar wording or ask an adult to confirm again when they mention their children’s ages.

This rule covers only the server record. Terminal logs, caller audio files and provider requests can still contain the words. For a real study I’d want fluent review of refusals and consent wording, plus an agreed policy for every recording and copy.

[Withdrawal tests](../tests/test_interview_flow.py) · [Saved-record checks](../tests/test_records.py) · [Retention limits](evaluation.md#screening-and-withdrawal)

## One conversation history across all four stages

I considered starting a fresh history after screening. That would lose details a caller volunteers early, such as mentioning bus fare while answering the age question. I keep one conversation across all four stages so the interviewer can use that information after both participation checks pass.

I also tested limiting the history to the last two exchanges. On [the same 18 histories](evaluation.md#which-changes-helped-on-identical-conversations), the automated reviewer rated 11 replies useful with the shorter history and eight with the full history. When I let six simulated callers answer the follow-ups, both versions earned 23 useful questions out of 36. I kept the earlier answers available for later corrections.

I changed how Gemini sees that history. It used to copy the opening words of previous questions. I now label older lines by speaker and keep the latest question and answer verbatim. That way “only on Saturdays” still sits next to the question it answers. This formatting leaves the original transcript intact.

**Trade-off** · Each request carries more text, and the interviewer still forgot a bus route during a five-minute call. On five late turns, the same four-word opening appeared five times before the prompt and formatting changes and three times after. On eight short correction histories, direct recall improved from five to eight, although two replies spoke from the caller’s point of view. Those tests changed the prompt and the formatting together.

[History formatting](../app/interview_flow.py) · [Five-minute call](evaluation.md#longer-conversation-and-interruptions)

## Fixed screening lines and live research questions

I tried generating every line. In one early replay the introduction came through in English as a claim that the interviewer was a student. I wanted consistent wording for six predictable moments, so I fixed the greeting with consent, consent clarification, age question, age clarification, silence check and goodbye. The voice service synthesizes all six during the call.

The [new follow-up review](follow-up-review.md) compares two sets of instructions. I kept the shorter edit that asks the interviewer to check the premise of each question. It specifically distinguishes a plan from a past event and leaves room for the participant to move on. Its two reviewers disagreed about how much this helped.

I also tried prepared follow-ups for travel and corrections. When the caller said the fever happened to their aunt, that path bypassed Gemini. It could also skip a direct question in the same answer. I removed those shortcuts so Gemini sees the whole answer and writes every research question. The caller’s script and expected answers stay in the test harness.

For example, if someone says “I trust the nurses, but I have to take two buses,” I’d like the interviewer to ask something like “What is that trip like for you?” That leaves room for the caller to describe the journey. Asking whether they trust the nurses repeats an answer. Asking what scares them about the trip invents a feeling. I use examples like this to judge replies.

**Trade-off** · A generated question can still lead the caller. In [turn 6](../examples/current/transcript.md), the caller said the hospital was far away. The interviewer suggested that distance might prevent vaccination before the caller had made that connection.

One earlier comparison changed both the prompt and the use of prepared questions. The proposed version produced 21 useful follow-ups out of 32 saved examples, up from 17. On ten fresh examples it produced three, down from four. It introduced pregnancy once and reversed the meaning of clinic hours twice. I rejected that version. Those counts compare two versions of the interviewer, so I can’t attribute the difference to the prompt alone.

I also tried giving the model a suggested direction and letting it decide when it had learned enough. It left a useful topic unexplored in five of six simulated interviews. I chose a configurable five-minute target after screening, checked between turns and during silence. The caller can stop sooner.

[Six fixed lines](../app/interview_flow.py) · [Question instructions](../app/services.py) · [Scenarios with answers volunteered early](../fixtures/interview_meaning.json)

## A one-second pause with extra time for unfinished answers

Pipecat lists French among Smart Turn v3.2’s supported languages and leaves Lingala off the list. The model listens to the audio at a pause to estimate whether the caller has finished. Since our callers can switch languages within an answer, I tested it on Lingala and mixed Lingala/French clips. [Pipecat’s language list](https://github.com/pipecat-ai/smart-turn#features) · [Published v3.2 CPU benchmark](https://huggingface.co/pipecat-ai/smart-turn-v3/blob/main/benchmarks/smart-turn-v3.2-cpu.md)

I kept the one-second wait after Silero detects silence. Smart Turn alone decided sooner at the final pause (0.52 s median versus 1.20 s), but split 13 of the 17 mixed-language answers early. The timer kept all 17 intact. In one replay, Smart Turn ended the caller’s correction after “It wasn’t me.” The timer also captured “It was my aunt,” so the interviewer could tell who had the fever.

**Trade-off** · Even a short, complete answer gets the full wait. Silero first needs about 200 ms of quiet, so a normal pause costs about 1.2 seconds. If the last words suggest more is coming, such as “mais” or “kasi” (but), I allow another 1.25 seconds. Resuming speech cancels the wait. A final transcript can cover just part of an answer.

| Policy after Silero detects a pause | Median decision time at the last pause | Answers split early out of 26 | Mixed answers split early out of 17 |
| --- | ---: | ---: | ---: |
| Current one-second wait | 1.20 s | 1 | 0 |
| Wait 800 ms | 1.00 s | 4 | 2 |
| Wait 600 ms | 0.80 s | 10 | 5 |
| Remove the fixed wait | 0.52 s | 22 | 16 |
| Smart Turn alone | 0.52 s | 17 | 13 |
| Smart Turn with a 600 ms or one-second wait | 0.80 s | 8 | 6 |
| Smart Turn with an 800 ms or one-second wait | 1.00 s | 3 | 1 |

I replayed 16 synthetic answers from two Docker calls and ten additional audio variants. The test ran Silero and Smart Turn locally and replayed saved interim and final transcripts. A clip counted as split if the policy ended a turn before the caller’s last speech segment. The current policy’s one split separated “Mbote” (hello) from the consent and age that followed. Both the current policy and Smart Turn waited through the two 1.65-second pauses after “mais.”

The decision time includes the configured 200 ms of silence and the wait at the **last** pause, even on a clip already split. It excludes reply generation and playback. The combined policies used the shorter wait when Smart Turn scored the pause at least 0.90. All timer variants kept the extra wait for a trailing connector. Smart Turn alone used its own timeout of up to three seconds.

I aligned transcripts to saved server timings where available. For the ten older clips I used the median offset of 112 ms from the two Docker calls. Shifting transcripts 80 ms later on those 16 Docker clips left the split counts unchanged. These scripted pauses tell me how the policies differ on these clips. Real callers could pause differently.

**If nobody answers**, a separate timer applies. During the interview, the agent checks in once after 12 seconds of inactivity. A second idle interval ends the call. The interview time limit can also end it. The agent can’t tell from silence alone whether a caller is thinking or the connection has failed.

[Turn rules](../app/turn_taking.py) · [Pause and overlap tests](../tests/test_turn_taking.py)

## Draft during the pause and confirm before speaking

I first waited until the caller’s turn ended before asking Gemini to write the next question. I wanted to use some of the [one-second wait](#a-one-second-pause-with-extra-time-for-unfinished-answers) without taking away the caller’s chance to continue. I now start a draft during the pause and hold it until the application accepts the full answer.

During the interview, a finalized transcript can start a draft if it doesn’t end in a continuation like “but.” If the caller resumes, Pipecat cancels the draft. Each later pause can start at most one replacement. Before releasing the draft, the application checks participation and verifies that the final conversation exactly matches the one Gemini saw. Screening and closing never use drafts.

In an early test with Gemini 3.8 Flash, I replayed the same audio with drafting off and on. Across four generated replies the median wait for received audio fell from 3.86 to 3.18 seconds. The correction itself took 82 ms longer on that run. With four replies and variable provider times, I treated that result as an estimate.

In the two later Docker calls with Flash-Lite, 12 reused drafts gave Gemini a median head start of 684 ms. All 12 still needed time after the turn ended to produce their first text. The head start measures how early generation began. Measuring the change in audible latency would require another matched run with drafting disabled.

**Trade-off** · A discarded draft still costs tokens. I originally allowed two drafts per turn. One caller paused after “for me” and again after “vaccines are important.” By the time the caller added “but I’m afraid of side effects,” both drafts had been canceled. I raised the limit to three so the full answer could get a head start too. If the caller continues, the agent still waits for the complete answer and can make a fresh request. The silence and interruption rules stay the same.

A matched draft once left the caller waiting through a 45-second harness timeout. The `used` flag recorded a matching transcript, with no proof of delivery. The agent now checks for a response leaving Pipecat’s speculation gate. If a released draft produces neither text nor an end within six seconds, the agent cancels it and submits the committed context once. This may cost one extra request during a stall. It never retries after a token, a response end, a new turn or a withdrawal. Check `reply_started`, `reply_text` and `reissued` in the record’s `prefetch` events when present.

[How to compare drafting on and off](harness.md#latency-replay) · [Changed answers and canceled drafts](../tests/test_interview_flow.py)

### Reusing the connection after an interruption

The interviewer now prefers HTTP/2 for the Google text stream. In eight paired synthetic tests on Vertex Global, I canceled an earlier request before each measured request. HTTP/1.1 opened a new connection eight times. HTTP/2 reused it eight times. Median time to first text fell from 1,147 to 797 ms. These timings cover the model request only. WebRTC still carries the call.

Canceling during a header write exposed a different failure. The next request could hit a broken connection. The agent allows one recovery for a transport error before the first chunk or an explicitly empty answer. A canceled turn, partial answer or safety refusal cannot trigger that recovery.

Pipecat separately retries a stalled first chunk once. For Flash-Lite I changed the first wait from 2.5 to 1.6 seconds and the retry’s wait from 5 to 4 seconds. The second value also controls the wait between later chunks. A shorter wait can abandon a valid slow response and cost another request. Neither setting guarantees a response time. The [stream tests](../tests/test_verification.py) cover stalls, interruptions and broken connections.

## One model writes the spoken follow-up

I kept Gemini 3.1 Flash-Lite on `minimal` as the sole writer of Bill’s research questions. It can [draft during a pause](#draft-during-the-pause-and-confirm-before-speaking). Once the caller finishes, the application checks that participation is still allowed and the draft matches the accepted answer. ElevenLabs then speaks the reply in Bill’s voice.

I tested a different way to spend that pause. Two models read the same conversation at the same time. The faster one wrote a brief acknowledgment while the other used more reasoning to write a question. Bill would speak both parts in sequence. I wanted to see whether a caller could hear a quick response and still get a more thoughtful question.

The strongest argument for trying it came from the questions themselves. On nine complete pairs in the first trial, the automated reviewer rated all nine slower questions useful, compared with seven from the fast model. When I added the acknowledgment to those same nine questions, only four complete replies passed. On unclear speech, the first model could commit to an interpretation just before the second asked the caller to repeat it.

I tried again with a one-to-three-word listening cue. With 3.5 Flash-Lite writing the question, a timing estimate put the question ahead of the cue on 5 of 15 turns. On another eight, it arrived more than 1.3 seconds after the cue could go to synthesis. The [two-model study](two-model-study.md) shows how I calculated this, what the reviewer saw and [how long the pauses lasted](two-model-study.md#pause-between-the-two-phrases).

**Advantage** · One writer can respond directly to a correction or ask for clarification. When the caller interrupts, there’s no second spoken message waiting to follow an outdated acknowledgment.

**Trade-off** · Bill stays quiet while a slow question finishes. Sometimes the slower model asked a better question. I’d revisit two models if listeners preferred the combined reply and the question still started promptly on slow turns.

This decision concerns what the caller hears. A canceled draft can trigger another request. [English translations](#keep-english-translation-separate-from-interview-decisions) and [post-call findings](#require-source-turns-for-each-post-call-finding) have separate jobs. I also tested a [background note writer](#use-shared-history-without-a-separate-note-writer) that never spoke.

## Use shared history without a separate note writer

I kept [one shared history](#one-conversation-history-across-all-four-stages) and left out a second model request that would summarize answers, corrections and open questions. In the experiment the writer worked in the background. Its latest notes could be a turn behind, exactly when the interviewer needed to respond to a new correction.

I compared the same ten fictional participants across three Gemini setups. Each interview had six follow-ups. Two automated reviewers evaluated the questions independently. To isolate the effect of notes, compare the last two rows. Both use the same topic guide.

| What Gemini received | Useful out of 60, reviewer A | Useful out of 60, reviewer B | Requests | Median time to a sentence | 90th percentile |
| --- | ---: | ---: | ---: | ---: | ---: |
| Conversation alone | 40 | 36 | 60 | 524 ms | 756 ms |
| Conversation and topic guide | 37 | 34 | 60 | 499 ms | 902 ms |
| Conversation, guide and background notes | 43 | 46 | 110 | 497 ms | 878 ms |

**Trade-off** · Leaving out the writer saved 50 requests across 60 follow-ups. Both reviewers rated more questions useful with notes than with the guide alone. I gave up that improvement because I still had to handle immediate corrections from the conversation, and the simpler version needed only one request per follow-up in this test.

The median time to a sentence changed little with the writer running in the background. Compared with the live default, the time by which 90% of replies were ready rose from 756 ms to 878 ms. That comparison changes both the guide and the notes. The small sample leaves uncertainty about how often the difference would recur.

The live agent can still [draft a question](#draft-during-the-pause-and-confirm-before-speaking) and [translate for review](#keep-english-translation-separate-from-interview-decisions) while the call continues. The [summary](#require-source-turns-for-each-post-call-finding) runs after the call.

[Planning experiments and research](evaluation.md#interviewer-comparison)

## Lower the volume before stopping playback

I considered stopping the moment Silero detected speech. That would give a short acknowledgment like “oui, oui” the same effect as a correction like “te” (no). I lower the outgoing audio to 25% of its normal amplitude first so the caller can take the floor without every overlap cutting off a question.

A short correction, two meaningful words in a partial transcript or a final answer beyond a simple acknowledgment can stop playback. Sustained speech can also interrupt after 550 ms even if no words have arrived. A recognized brief acknowledgment cancels that timer and restores the volume.

I played a burst of noise, “oui, oui” and a spoken correction over the interviewer. The first two left the greeting playing. For the correction I checked that the received audio fell quiet. A cancellation event alone could refer to an unused draft.

**Trade-off** · The caller can hear both voices while the agent decides. In two Docker calls the client reported playback stopping 1.04 and 1.05 seconds after the interrupting clip began. That interval includes the start of the recording and detection time. The 550 ms timer measures only the sustained overlap. Neither measurement identifies the last sound at a listener’s ear.

[Overlap logic](../app/turn_taking.py) · [Audio checks](harness.md#turn-taking-regression) · [Saved interruption scenarios](../fixtures/turn_taking.json)

## Replay a prerecorded caller over WebRTC

I needed to replay an interruption at the same point in a question without having to speak Lingala. A live microphone would vary my timing and pronunciation. A text simulation would skip recognition, playback and interruptions. I built a small test program, the **harness**, that sends Jessica’s prerecorded answers over WebRTC. The interviewer receives only the audio and responds live.

**Trade-off** · A fixed answer can sound unrelated to the question the interviewer just asked. I use audio replay for timing and interruptions. To judge follow-ups, I also ran text interviews with a simulated caller that could respond to the actual question. I excluded a 50-session run from quality claims because the simulator substituted answers after rate limits.

I measured two different waits.

| Measurement | Start | End |
| --- | --- | --- |
| Pipecat server | Estimated start of caller silence | Server starts sending speech |
| Test caller | End of the recorded answer | First received audio above the speech threshold |

The clocks start at slightly different points. Subtracting them won’t isolate network delay. Neither includes the physical speakers. The separate interruption clock starts when the caller clip begins during playback.

I ran the [Docker comparison](follow-up-review.md#what-the-caller-waited-for) with two API keys and the sample voice ID. Both harness calls received the goodbye before disconnecting. The tests used synthetic caller audio, so microphone echo and packet loss remain unverified.

[Run the harness](harness.md#run) · [Sample timings](../examples/current/timing.csv) · [Docker call results](../README.md#what-the-call-record-shows)

## Keep English translation separate from interview decisions

I needed English to review the interview. Translating each answer into English before making a decision would make the caller wait and give the translator a chance to change the meaning. I use the original transcript for eligibility and follow-ups. A separate task translates both speakers for review.

In a Docker call the synthetic caller gave their age as 25. The original transcript and the age check both said 25. The English caption said 15. Keeping captions out of the decision protected the caller from that translation error. A recognition error could still affect both the decision and the caption.

**Trade-off** · English translations can arrive late, out of order or fail entirely. Each one carries a turn number. The default translator is Gemini 3.5 Flash-Lite with Gemini 3.1 Flash-Lite as a fallback. I mark fallback translations uncertain and keep the original transcript available.

Testing with only an API key exposed an eight-second deadline the translation service rejected and a fallback model the account couldn’t use. I changed the deadline to ten seconds and replaced the fallback. In two Docker calls the backup handled a rate limit while speech continued. After a later post-call HTTP 429, I separated the routine caption and interview models. On six fictional snippets 3.5 translated in 0.94 s at the median and 3.1 in 1.00 s. Both preserved the tested negation. The new sample used a fallback after a 503. Shared service limits can still affect both models.

[Translation queue](../app/bot.py) · [Translation instructions](../app/translation.py) · [Failure and fallback tests](../tests/test_verification.py)

## Require source turns for each post-call finding

I chose findings with source turns because callers can correct themselves. In the [longer call record](../examples/current/call.json), turn 3 describes a fever after vaccination. Turn 4 clarifies that the caller’s aunt had the fever. The finding cites both turns. The [transcript](../examples/current/transcript.md) also shows whether the next spoken question used that correction.

For an eligible interview, the application saves the transcript and timings first. After the call, Gemini proposes findings with caller turn numbers. The application looks up those turns and copies the recognized words into each finding. If a finding cites the answer before an interrupted reply, it must also cite the following caller turn when available. A finding marked `corrected` needs at least two distinct sources. If it cites the turn after an interruption, it must include the preceding turn in that pair. Citing the aunt’s correction alone would leave out the original account.

A valid citation alone cannot show that a finding is supported. I added a second request after hangup to check the meaning against the cited turns and any later corrections. The reviewer can select only existing indexes. It cannot add or rewrite a claim. This runs only if there are eligible findings. A 429, 502, 503 or 504 can trigger one fresh extraction and review with Gemini 3.5 Flash-Lite. Both attempts share a twelve-second deadline. The record identifies the model and any `fallback_after` error code.

**Trade-off** · This adds a post-call request and can remove a legitimate finding, especially when an interruption changed the subject. The same model can miss the same mistake twice. An unavailable review leaves the transcript and timings intact and withholds unreviewed claims.

I tested missing citations, conflicting findings, invalid output, provider failure and [withdrawal](#ending-the-call). If extraction fails, the original eligible record survives. A status of `complete` means the returned findings passed the checks. The sample still missed the request for clearer explanations.

[Record writer](../app/records.py) · [Evidence and failure tests](../tests/test_records.py) · [Review the sample](follow-up-review.md#listen-for-three-moments)

[Back to design choices](../README.md#design-choices)
