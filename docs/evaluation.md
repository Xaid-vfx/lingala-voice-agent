# Earlier interviewer comparisons

These experiments used Gemini 3.5 Flash-Lite as the baseline. For the current Gemini 3.1 Flash-Lite interviewer, see the [call review](follow-up-review.md), [recording](../examples/current/conversation.mp3) and [call record](../examples/current/call.json).

## Latency

Each run used the same ten synthetic caller inputs, verified by PCM hashes including inserted silence. The greeting is excluded. Times are in seconds from the end of the caller clip to the first received agent audio above the harness threshold. The last column measures a different interval, from the start of the interrupting clip to the client playback-stop event. Neither measurement includes the physical speakers.

| Run | Mean | Median | P90 | Max | Below 2 s | Stop event |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Previous | 2.33 | 2.35 | 2.46 | 3.04 | 2/10 | 1.039 |
| Intermediate | 2.00 | 1.77 | 2.54 | 2.98 | 6/10 | 1.062 |
| Final 3.5 run | 1.88 | 1.71 | 2.29 | 2.34 | 7/10 | 1.054 |

All three runs used Scribe v3 Live, Gemini 3.5 Flash-Lite with minimal thinking in Vertex AI Mumbai, and Eleven v4 Turbo. The intermediate run changed the interview prompt, history format and draft replacement policy. Its greeting invented a student identity in the English gloss. The final run also changed the consent task to avoid self-introductions and state the rights separately. Differences between runs include provider variability.

On the final run, Pipecat attributed an average of 1206 ms to detecting the end of speech, transcription and deciding when to answer, 213 ms to model and text aggregation time still on the response path, and 166 ms to first synthesized audio. The server reused 8 of 13 drafts. The previous run reused 2 of 8. A draft saves time by starting during a pause. Abandoned drafts still cost tokens. The first received audio also includes transport and buffering.

## Follow-up review

Older exchanges now carry speaker labels in a chronological record. The last question and the latest reply remain ordinary dialogue. This gives the model previous answers and questions while reducing the tendency to copy a long series of similar assistant turns. The original Pipecat conversation is unchanged. Earlier model questions can still bias the next reply.

On five previously recorded late turns, the identical four-word opening appeared five times with the old prompt, five with background notes and three with the revised interviewer. A local Gemma 4 31B comparison took a median 3.56 seconds just to produce a usable sentence on those five turns. On eight correction histories Flash 3.8 identified the relative in one difficult example but took a median 1.88 seconds to a sentence versus 0.46 for Flash-Lite with the same short instruction. Locations differed. One separate Flash 3.8 follow-up timed out. These small comparisons informed the choice to keep one live interviewer. They do not establish general model rankings.

On eight short histories with a correction, a distraction and a direct English recall question, the revised model returned the target detail eight times, up from five. Two of those eight replies adopted the caller’s point of view. Recognizing a detail in a direct question is easier than using it appropriately while interviewing.

## Model selection

I compared four models on the same 12 new fictional Lingala/French histories, once per model. Six asked for a specific fact or whether it was known. Six invited a follow-up. The timing covers all 12 requests, from sending the text to Pipecat producing the first complete sentence. It excludes recognition, synthesis and playback.

| Model | Direct answers | Median | P90 |
| --- | ---: | ---: | ---: |
| Gemini 3.5 Flash-Lite, minimal | 3/6 | 528 ms | 778 ms |
| Gemma 4 31B on Sarvam | 5/6 | 331 ms | 567 ms |
| Qwen 3.8 27B on Groq | 3/6 | 201 ms | 250 ms |
| Sarvam 105B Conversations | 0/6 | 258 ms | 323 ms |

I counted a direct answer only when the interviewer supplied the requested fact or acknowledged missing information and stopped. For example, Gemini asked whether Monday was correct after the caller had already corrected Wednesday to Monday. Gemma answered Monday directly. Hosted Gemma merits a closer look, though it also missed a correction from SMS to a voice message. The earlier local Gemma timing came from different inputs and hardware. I had already tested Gemini in longer audio calls with interruptions. I kept it after reviewing [how the interviewers handled a refusal](decisions.md#earlier-comparison-with-hosted-gemma).

## Longer conversation and interruptions

A separate 21-clip call with the same interview logic ran for roughly five minutes. Median time to received audio was 1.90 seconds, p90 was 2.26 seconds and 13 of 21 responses came in under two seconds. Brief noise and an acknowledgment left the greeting playing. The 600 ms gap and the 1.65 s pause after a connector both stayed within one turn. A correction stopped playback in 1.018 seconds from clip start. A separate six-clip turn-taking run passed the same checks with a 1.065 second stop event.

The long call exposed three distinct failure modes. The agent forgot the bus route, used an imprecise term for the aunt, and repeated “SAMU” after recognition changed “samedi” (Saturday). The post-call extractor correctly cited the aunt correction. Some background translations hit HTTP 429 during concurrent calls and were marked unavailable. Audio continued.

## Screening and withdrawal

Consent and adult eligibility must be confirmed before interview questions. The sample gives both in one answer. A normal request to finish keeps eligible answers. Failed screening or explicit withdrawal suppresses research text in the server JSON and skips extraction. Provider requests, terminal logs and separate harness audio have their own retention. Local screening has limited vocabulary. Indirect refusals can be missed and refusal of an appointment can be mistaken for withdrawal. An actual study needs fluent language review, approved consent wording and a retention policy. [How the four stages work and what the screening tests caught](decisions.md#pipecat-flows-with-explicit-participation-rules).

## Interviewer comparison

At this stage I kept **Gemini 3.5 Flash-Lite with minimal thinking** for the interview. Hosted Gemma was faster and often got higher scores. The choice came down to how the interviewer responded when a caller set a boundary. [Read both follow-ups in English](decisions.md#earlier-comparison-with-hosted-gemma).

### How I compared interviewers

I used fictional Lingala and French conversations. First I gave each version the same conversation up to the next question. Then I let a simulated caller respond to each new question using a private profile. Only the simulator and reviewers saw the profile. This let me check whether a promising opening actually led to useful information several turns later.

| Test | What stayed the same | What I compared |
| --- | --- | --- |
| One reply at a time | 18 conversation histories, including two direct recall tasks | 19 approaches to prompts, reasoning, memory, planning and model choice |
| Development | Six fictional callers, six follow-ups per interview | Nine versions across 54 interviews |
| New callers | Ten previously unused profiles, six follow-ups each | Six versions across 60 interviews |
| Longer stories | Six additional profiles with longer answers | Four versions across 24 interviews |

For each question I checked whether it followed what the caller actually said, respected corrections and refusals, and invited a new detail. A useful reply scored at least four out of five. A separate count credits a new detail only when the reviewer judged that the question elicited it. A talkative caller can volunteer a useful story after a poor question.

Gemini 3.8 Flash simulated the callers and graded the interviews in separate requests. Gemini 2.5 Flash provided a second review of the last two rounds. Reviewers did not see the model names or latency. They can share biases and miss language errors. The profiles are the independent examples here. Sixty questions from ten profiles still represent just ten people’s fictional stories.

### Which changes helped on identical conversations?

| Approach | Useful replies out of 18 | Median time to a sentence |
| --- | ---: | ---: |
| Gemini, minimal thinking, shared history | 8 | 497 ms |
| Keep only the last two exchanges | 11 | 483 ms |
| Raise thinking to low | 11 | 2,148 ms |
| Draft in English and translate to Lingala | 6 | 1,003 ms |
| Write notes before asking | 8 | 1,156 ms |
| Simulate three possible conversation paths before asking | 10 | 5,531 ms |
| Hosted Gemma with the same instructions | 13 | 282 ms |

Cutting the history looked promising until I let the callers answer. In development, the shorter history and the full conversation each produced 23 useful questions out of 36. The full conversation retained earlier details for the next correction. Simulating several possible paths took over five seconds per question at the median. I also tried running that work in the background. It produced 25 useful questions out of 36, compared with 26 using just the same topic guide. I dropped that extra step.

### Did the next question uncover anything new?

The ten new profiles gave 60 questions per version. “Useful” and “New details” below come from the first reviewer. A topic guide lists areas worth exploring. Background notes summarize what the caller already said, and become available on a later turn. Comparing the guide alone with the guide plus notes isolates the contribution of the notes.

| Interviewer | Useful out of 60 | New details | Median | 90th percentile |
| --- | ---: | ---: | ---: | ---: |
| Gemini 3.5 Flash-Lite, minimal | 40 | 46 | 524 ms | 756 ms |
| Gemini with topic guide | 37 | 45 | 499 ms | 902 ms |
| Gemini with guide and notes | 43 | 50 | 497 ms | 878 ms |
| Hosted Gemma | 41 | 49 | 269 ms | 475 ms |
| Hosted Gemma with guide | 39 | 48 | 283 ms | 401 ms |
| Hosted Gemma with guide and notes | 47 | 51 | 305 ms | 482 ms |

The clock runs from sending the text request until Pipecat has a usable sentence, including any preparation the interviewer waited for. It excludes speech recognition, overlapping draft time, voice synthesis and playback. The 90th percentile is the time by which nine in ten replies were ready. Gemini ran on Vertex AI in Mumbai and Gemma ran on Sarvam, so these timings also reflect different networks and hosting.

Gemma with notes earned the highest average score in the first review. Its advantage over plain Gemini was 0.18 on a five-point scale. Resampling the ten profiles produced a 95% interval from −0.07 to +0.48. That range includes a small loss. The two reviewers also credited the same Gemini interviews with 46 and 31 new details respectively. I treated the scores as a way to find conversations worth reading.

The longer stories exposed a limit of the score. The first reviewer rated 22 of 36 questions useful for Gemma with a guide and 14 for plain Gemini. Yet all three Gemma versions pursued a detail the caller had explicitly declined to share. The second reviewer flagged only one of those three replies. I read the actual questions before deciding how much weight to give that result. [Why I left the background note writer out](decisions.md#use-shared-history-without-a-separate-note-writer).

### Did faster text also produce faster audio?

I passed three more histories through Pipecat and the same ElevenLabs Dialogue voice. I started the timer when the complete text history entered the pipeline and stopped it when the first synthesized audio frame arrived.

| Situation | Gemini | Hosted Gemma |
| --- | ---: | ---: |
| Caller corrected who had the fever | 733 ms | 428 ms |
| Caller declined to identify someone | 745 ms | 485 ms |
| Caller finished one topic and offered another | 702 ms | 344 ms |

Gemma reached audio sooner in all three cases. Gemini ran first, then Gemma. This small check omits the time to detect silence, recognize speech and deliver sound to a listener. [The WebRTC measurements](#latency) include those earlier steps and the time to receive audio.

### Research behind the experiments

I adapted the ideas below to a short voice interview. The numbers above come from this project’s own tests.

- [InterviewBench](https://aclanthology.org/2026.findings-emnlp.2141/) separates choosing the next question from sustaining an interview. That motivated the two test formats.
- [SparkMe](https://arxiv.org/abs/2602.21136) explores topic coverage, unexpected themes and planning through simulated conversations. I tested three possible paths both before asking and in the background, adding the time to a usable spoken sentence as a constraint.
- [Park and colleagues](https://arxiv.org/abs/2411.10109) used interviews to capture detailed individual accounts. [Torchbox’s account of building a voice interviewer](https://torchbox.com/thinking/building-an-ai-interviewer-to-scale-user-research/) describes how they guided follow-ups. These informed my tests of shared history, topic guides and notes.
- [IrokoBench](https://arxiv.org/abs/2406.03368) investigates language and translation in African-language evaluation. I tried a different task here, drafting a question in English and translating it before speaking.
- [DeepListenBench](https://arxiv.org/abs/2612.12757) distinguishes remembering a fact from detecting contradictions and eliciting information. I scored those behaviors separately and read the refusal cases by hand using the supplied English translations.

[Back to design choices](../README.md#design-choices) · [How the live interviewer works](decisions.md#choosing-the-live-interviewer)
