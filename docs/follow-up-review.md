# What changed in the Lingala interview?

[Listen to the 2:22 call](../examples/current/conversation.mp3) · [Bilingual transcript](../examples/current/transcript.md) · [Compare both interviews in English](../examples/current/transcript.md#interviewer-comparison) · [Check the JSON](../examples/current/call.json) · [See the timings](../examples/current/timing.csv)

**The new agent replied sooner and handled a spoken correction more clearly. Its follow-ups still vary.** In the same ten-clip interview, median wait fell from 2.25 to 1.82 seconds. In separate adaptive interviews two automated reviewers each rated five more questions useful per 100. The gain disappeared on a fresh subset, and the new interviewer elicited fewer details overall. The synthetic interviews still need review by fluent speakers.

## Listen for three moments

1. **The interruption at 43 seconds.** The participant first says they had a fever, then interrupts to say it was their aunt. The old question translated roughly as “Why does that threat matter bother you?” The new one uses “tante na yo” and asks how that experience shaped their thoughts about vaccination. The JSON cites both sides of the correction.
2. **The garbled reply on turn 5.** The caller wanted clear answers. Recognition broke the sentence into fragments. The old agent asked how the participant would protect their children if they were refusing vaccines. Neither premise was established. The new agent asked them to repeat. The prerecorded caller then advanced to the next clip, which a real participant might not do.
3. **The wrong verb on turn 8.** Recognition preserved “le centre ferme” (the centre closes). The generated question used “efungwaka” (opens). The mistake appears in the generated text before synthesis. The written finding still captures the conflict with working hours. A good summary can hide a bad spoken question.

The final record has four findings. The aunt, trust in nurses and access are supported by turns 3–4, 6–7 and 6–8. Turn 9 supports a request for information about the participant's children, with less confidence because recognition fragmented the answer. The caller never agreed to vaccinate them. The record misses the request for clearer explanations on turn 5. The sample is the unedited server output.

## What the caller waited for

I matched the ten incoming PCM clips by hash, including two pauses. All three runs used Docker, the Gemini Developer API, Scribe v3 Live and ElevenLabs Dialogue with Bill. The original ran before these changes. The middle run kept the earlier interviewer model with revised instructions and moved routine captions to 3.1. The selected version runs those captions on 3.5 and uses 3.1 for live questions. Both use minimal thinking. These runs happened at different times, so model and service load can both affect the result.

| End of clip to first received speech | Mean | Median | P90 | Worst | Under 2 s |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original 3.5 | 2.602 s | 2.251 s | 3.943 s | 4.042 s | 4/10 |
| Revised 3.5 | 2.473 s | 2.441 s | 3.025 s | 3.460 s | 1/10 |
| Revised 3.1 | 1.853 s | 1.823 s | 1.942 s | 2.440 s | 9/10 |

The measured interval ends at the receiving client. Physical speakers can add delay. It includes the closing line and excludes the greeting. For the nine generated responses alone, original and selected medians were 2.321 s and 1.826 s. P90 is the ninth sorted value in a ten-reply sample. These are observations, not service guarantees.

The clips contain some trailing silence. I also estimated the end of voiced speech using the last 20 ms frame above 300 RMS on signed 16-bit PCM. Quiet sounds can fall below that threshold.

| Estimated end of speech to first received speech | Mean | Median | P90 | Worst | Under 2 s |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original | 2.646 s | 2.341 s | 3.943 s | 4.062 s | 4/10 |
| Selected | 1.898 s | 1.843 s | 2.102 s | 2.440 s | 8/10 |

| Mean contribution in ms | Original | Revised 3.5 | Selected 3.1 |
| --- | ---: | ---: | ---: |
| Silero silence threshold | 200 | 200 | 200 |
| Recognition after endpointing | 326 | 324 | 340 |
| Remaining turn wait | 611 | 614 | 599 |
| Model time still on the critical path | 846 | 728 | 141 |
| Sentence assembly | 124 | 93 | 91 |
| Synthesis to first audio | 122 | 133 | 124 |
| Other server work and output | 89 | 92 | 89 |
| Server total | 2,319 | 2,184 | 1,585 |
| Client interval less server interval | 283 | 290 | 269 |

Pipecat divides the server interval among components. The table averages those contributions, using zero for absent entries, with rounding. The caller can resume speaking while a draft is pending. The old and selected runs each used eight drafts and discarded five and six respectively. **141 ms is the average model wait left after overlap.** Adding the entire generation time again would double count it. The client residual includes different clock boundaries.

**Interruption.** The playback-stop event arrived 1,058 ms after the correction clip began in the original and 928 ms in the selected run. From the first voiced caller frame to the last overlapping agent frame I measured about 1,093 and 950 ms. Both runs kept a 600 ms pause and a 1.65 s pause after “mais” inside one turn. Neither spoke over an unfinished answer. One interruption per sample cannot establish a reliable speedup.

**Separate six-clip check.** A background bump and “oui, oui” left the greeting playing. The spoken correction stopped playback after 1,020 ms. The agent referred to the relative and closed on request. A pause after “Mbote” split the greeting from consent into two internal turns. No reply played between them. The six waits from estimated last speech averaged 1.901 s, with median 1.780 s, P90 and maximum 2.420 s. The [turn-taking tests](decisions.md#a-one-second-pause-with-extra-time-for-unfinished-answers) explain why I retained the pause settings.

## Were the questions better?

I compared three interviewers on 20 fictional profiles, ten with short answers and ten with longer stories. Each profile started with the same answer in each version. A simulated caller responded to the actual question using private notes. Each interview continued for five follow-ups. The agent never saw the notes, intended answers or grades. The first 12 profiles informed selection. I then checked eight further profiles with both models using global Vertex. The earlier text runs used Mumbai Vertex for 3.5 and global Vertex for 3.1. The WebRTC timings above use a separate API-key path.

Two automated reviews assessed original-language exchanges without model names or timings. The first used Gemini 3.8 Flash, which also simulated participants in separate requests. It checked new information against the fictional profile. The second used Gemini 3.5 Flash-Lite and saw no profile. A score of 4 or 5 means a relevant, neutral invitation to add information or an appropriate repair. A turn can earn one new detail if the response adds a relevant fact supported by the profile. All systems are related models, and their scores can share biases.

| Measure | Original 3.5 | Revised 3.5 | Selected 3.1 |
| --- | ---: | ---: | ---: |
| Useful on first 60, reviewers 1 / 2 | 31 / 38 | 39 / 38 | 39 / 45 |
| Useful on next 40, reviewers 1 / 2 | 25 / 27 | 24 / 22 | 22 / 25 |
| Useful on all 100, reviewers 1 / 2 | 56 / 65 | 63 / 60 | 61 / 70 |
| Both judged useful | 46 | 48 | 48 |
| New details, first 60 and next 40 | 43 + 31 | 45 + 31 | 45 + 24 |
| Useful on 50 longer answers, first review | 25 | 30 | 30 |
| New details on 50 longer answers | 35 | 35 | 30 |
| Repeated question, reviewers 1 / 2 | 9 / 7 | 9 / 14 | 15 / 8 |
| Unsupported premise | 10 / 2 | 6 / 1 | 8 / 1 |
| Topic drift | 3 / 0 | 1 / 0 | 6 / 0 |
| Awkward phrasing | 14 / 5 | 11 / 6 | 5 / 0 |
| Leading question | 1 / 6 | 2 / 2 | 2 / 6 |

The two reviewers agreed on the useful threshold for 65 of the selected 100. With 8,000 paired resamples of the 20 profiles, the 95% intervals for the five-point improvement were −9 to +19 and −8 to +18 percentage points. New details fell five points (−17 to +7). On the eight additional profiles alone the decline was 17.5 points (−32.5 to −5). These intervals omit selection effects, reviewer bias and variability between calls.

The 85% usefulness goal remains out of reach in these tests. Both reviewers put repetition above 5%. They disagree about whether assumptions fall below 5%. Nine of the first reviewer's 15 repeat flags came on the fifth follow-up. Only four overlapped with the second reviewer's eight. Forcing five questions can exhaust a small synthetic story. Real calls end on request or at the configured limit, and a real caller may introduce new topics.

| Participant's point, translated | Original | Selected |
| --- | --- | --- |
| They wanted to ask privately, away from co-workers. | “Why did you want to do it in secret?” | “What do you think could help to have those private consultations?” |
| They could only visit on Saturday. | “How is Saturday good for you?” | “Why did you choose Saturday to go get the vaccine?” The caller had only asked to talk. |
| Two letters were both in French. | Assumed they helped make a decision. | Confused a second letter with a second vaccine. |

A participant who declined family questions was asked about their personal life. One reviewer flagged this as pressure. The agent should have followed the meeting topic instead. Declining a subject still depends on interpretation. [Withdrawal of consent](decisions.md#ending-the-call) is a separate application decision.

## Where meaning is lost

I tested ten matched fictional histories per language, including one direct recall question, on the original 3.5 model. The prompts differed in the requested response language. I graded the same outputs again grouped by target language after the initial mixed rubric penalized requested English.

| Input | Useful English replies | Useful Lingala replies |
| --- | ---: | ---: |
| English | 10/10 | 3/10 |
| Lingala | 8/10 | 5/10 |
| Lingala and French | 8/10 | 6/10 |

The model could often recover the point in English even from mixed input. Producing a useful Lingala question was harder, including with English input. This implicates expression as well as recognition and interview judgment. A grader may itself understand English better. These examples cannot assign a precise share of errors to each stage.

**Recognition.** I checked archived human speech locally against clip hashes and word counts. On 20 WAXAL clips Scribe made 108 edits in 359 words and Gemini Transcribe made 120. On ten FLEURS clips the counts were 16 and 18 in 125 words. Combined error rates were 25.6% and 28.5%. On 13 synthetic switches within a sentence Gemini did better, 4.4% versus 15.8%. I kept [Scribe](decisions.md#elevenlabs-scribe-v3-live-for-lingala-and-french) for its quicker finals and two stop-request checks. The public audio cannot establish spontaneous interview accuracy.

**Fragmentation.** Even the whole synthetic clip for turn 5 produced a different word for “answers.” Splitting it reproduced the error, and confidence scores overlapped those of correct words. A longer pause alone would not recover that word. Substituting intended text for recognition on eight earlier turns changed usefulness from 4 to 4 and from 2 to 3 in two scoring batches. The scoring context itself affected the result.

**Memory.** In 12 histories I changed a fact and asked for it immediately or after six intervening exchanges. A direct answer had to contain the corrected value, omit the superseded one and avoid asking back. The scores were 22/24, 19/24 and 23/24 respectively. The final miss confused three hours overall with one hour in the office. Spelling variants can fail this strict check. The selected version reached 95% on that narrow test. I cannot certify 95% correct handling of spontaneous corrections. The letter error above illustrates the difference between retrieving a word and understanding what it refers to.

**Translation.** The sample's second caption suggests the caller is preparing side effects. The intended statement concerns fear. The caption is marked uncertain after a 503 and a fallback. Earlier, an English caption changed age 25 to 15. Screening and the model receive original words, never these translations. Without fluent review I can check quoted sources, spoken overlap and obvious contradictions more reliably than pronunciation, tone or naturalness.

## Which changes earned a place?

- **One generated question.** I added a brief instruction to check the question's premise, distinguish plans from events and clarify broken speech. The [prompt](../app/services.py) contains no participant-specific replies. On 16 new identical histories with that prompt, 3.1 produced a usable sentence in 736 ms at the median on the key route versus 1,418 ms for 3.5. It also drew five unsupported-premise flags versus one. I kept 3.1 for responsiveness and direct retrieval. The sample shows both its benefit and its limits.
- **Delivery check.** A stalled call once timed out after 45 seconds. A matching draft had been recorded as used, although no reply reached the caller. The [flow](../app/interview_flow.py) now watches the output after Pipecat releases the draft. Six seconds without text or an end triggers cancellation and one committed request. New speech, a partial reply, an explicit end or a closing transition disarms it. In local fault injection the silent case went from no text to one reply, and the healthy case still used one request. This reproduces the missing-delivery failure. Its original provider or scheduling trigger remains uncertain.
- **Evidence check after hangup.** Correctly citing a turn does not make the inference true. The [record writer](../app/records.py) saves the eligible transcript first, validates source IDs and correction pairs, then asks for just the indexes supported by the cited words and later account. Errors withhold unverified claims. Both requests and any temporary-error fallback share a 12-second deadline. Nothing waits on this while the participant is speaking.

Each verifier saw 12 supported claims and 12 deliberately wrong ones individually. Gemini 3.5 passed all 24. Gemini 3.1 returned 22 correct decisions, a server error and one false acceptance. Asking whether vaccination was possible at the market became wanting a dose there. Gemini 3.5 made a similar mistake approving a finding about the children in a real-provider synthetic call. I would inspect actionable findings against the audio. The status `complete` describes a processing outcome.

### Alternatives I left out

| Approach | Evidence |
| --- | --- |
| Rewrite the whole prompt in simpler language | Improved from 18 to 24 useful replies on 36 fixed histories. Fell from 29 to 23 on 40 adaptive turns. |
| English planning, style cue or different history format | 12, 18 and 14 useful replies on 36 histories versus 19 in the same round. |
| Special instructions for fragmentary speech or question marks | Gains reversed on further examples. The question-mark rule fell from eight useful answers to five on 12 mispunctuated or real questions. |
| Explicit ban on persuasion and presumed impact | The new instruction scored 13/24 against 14/24. It doubled unsupported flags from two to four. |
| Direct later turns toward a fresh subject | On 36 later histories usefulness rose from 19 to 21, but drift rose from three to five. Adding reasoning alone scored 19 and added 463 ms at the median. |
| Filter repetitions by matching words | A character similarity threshold of 0.6 would flag 15 questions, only four of the first reviewer's 15 repeats. A lower 0.45 threshold flagged 63 of 100. |
| Give a separate model the acknowledgment | Timing sometimes worked. The cue often sounded like agreement and could be followed by silence. See below. |

[Earlier experiments](evaluation.md#interviewer-comparison) covered a background note writer, topic guides, additional planning, speech services and hosted Gemma. The interviewing criteria draw on [FHI 360's qualitative field guide](https://www.behaviourchange.net/docs/qualitative-research-methods-a-data-collector-s-field-guide.pdf#page=56). [IrokoBench](https://arxiv.org/abs/2406.03368) motivated considering language effects separately. The numbers here come from this project.

## Could a second voice request cover the wait?

Sometimes. I tried two models in parallel on 16 synthetic histories. A short acknowledgment followed by a question sounded promising when the two texts reached ElevenLabs 1.3 seconds apart. Across three examples the median pause between phrases was 540 ms, close to 500 ms when I sent both together. At 1.8 seconds apart the pause grew to 1,020 ms.

The [two-model study](two-model-study.md) compares the [pauses between phrases](two-model-study.md#pause-between-the-two-phrases) and explains why I [kept one interviewer](decisions.md#one-model-writes-the-spoken-follow-up). Both versions in the WebRTC comparison used a single interviewer.

## Cost and reliability

The selected model consumed 61,789 input and 2,555 output tokens across 100 adaptive questions versus 52,318 and 1,798 originally. These counts exclude caller simulation, evaluation, translations, canceled drafts and findings. The standard interviewer needs no second live model request per question. Drafts can add requests even when discarded. An eligible summary with candidate findings ordinarily adds two after hangup. Voice costs depend on speech duration and synthesized text. The 18 individually synthesized chunks and nine shared-context renders used 941 characters of synthetic input before any provider accounting.

The original sample needed a retry after a 503. One intermediate run finished the audio but lost its summary to a 429. Separating caption traffic, limiting retries and checking draft delivery reduces the effect of some failures. It cannot guarantee provider capacity. Rate limits also occurred during the parallel study.

**Limits.** These results come from synthetic interviews. A field evaluation would need spontaneous Lingala/French conversations, independent transcriptions, fluent reviewers and a wider range of network conditions.
