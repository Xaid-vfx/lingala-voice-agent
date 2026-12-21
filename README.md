# Lingala Voice Agent

This Dockerized Pipecat agent conducts interviews about vaccination in Lingala. After verbal consent and an 18+ check, it asks open-ended questions and follows up on answers. Callers can switch to French mid-sentence, interrupt, skip questions or stop.

[Sample calls](#sample-calls) · [Architecture](#architecture) · [Design choices](#design-choices) · [Run locally](#run-locally) · [Testing and evaluation](#testing-and-evaluation) · [Known limitations](#known-limitations)

## Sample calls

| Interview | Caller interrupts | Files |
| --- | --- | --- |
| **1:06** · Jessica interviews Bill | **00:39** | **[Original JSON](examples/short/call.json)** · [Bilingual transcript](examples/short/transcript.md) · [Audio](examples/short/conversation.mp3) · [Timings](examples/short/timing.csv) |
| **2:22** · Bill interviews Jessica | **00:43** | **[Original JSON](examples/current/call.json)** · [Bilingual transcript](examples/current/transcript.md) · [Audio](examples/current/conversation.mp3) · [Timings](examples/current/timing.csv) |

In both calls, the caller interrupts to clarify that their aunt had the fever. Listen for *tante* in the next question. The longer call also explores trust, travel and clinic hours.

Both callers use prerecorded synthetic speech. The interviewer receives only audio and generates every research question live. Both callers asked to stop before the [five-minute target](docs/harness.md#optional-settings).

## Architecture

WebRTC carries audio both ways. [Pipecat Flows](https://docs.pipecat.ai/pipecat/flows/introduction) tracks consent, eligibility, interviewing and closing. Python rules decide when Gemini can ask a question. English translations run separately for review.

[![Pipecat voice pipeline showing interview stages, turn detection, interruption handling and the call record](docs/architecture.png)](docs/architecture.png)

[Full-size diagram](docs/architecture.png) · [SVG](docs/architecture.svg) · [Editable Excalidraw](docs/architecture.excalidraw)

## Design choices

### Architecture and models

#### Separate speech recognition, interviewing and synthesis

I chose a cascade over speech-to-speech so I could control the interview and swap providers independently.<br>
The transcript gives my code a chance to check consent and eligibility before Gemini asks a question.

- **Advantage** · I could compare recognizers on identical recordings without changing the interviewer or voice.
- **Trade-off** · Each stage can add delay. Gemini reads the words without hearing tone.

[<kbd>View in Detail</kbd>](docs/decisions.md#separate-speech-recognition-interviewing-and-synthesis)

#### ElevenLabs Scribe v3 Live for Lingala and French

I configured Scribe for Lingala with French and English hints so one recognizer can follow a language switch.<br>
I replayed a request to stop in two voices. The exit rule caught both Scribe transcripts and missed both Gemini transcripts.

- **Advantage** · Across 58 clips, median time to final text was 323 ms with Scribe versus 484 ms with Gemini Transcribe.
- **Trade-off** · On 13 synthetic mid-sentence switches, Scribe’s word error rate was 15.8% versus Gemini’s 4.4%.

[<kbd>View in Detail</kbd>](docs/decisions.md#elevenlabs-scribe-v3-live-for-lingala-and-french)

#### Gemini 3.1 Flash-Lite for live questions

I compared Gemini 3.1 and 3.5 Flash-Lite on 16 matched conversation histories through the Developer API.<br>
I chose 3.1 because it produced a usable sentence sooner, giving speech synthesis an earlier start.

- **Advantage** · A usable sentence took 736 ms at the median with 3.1 versus 1,418 ms with 3.5.
- **Trade-off** · An automated reviewer flagged five unsupported assumptions with 3.1 and one with 3.5.

[<kbd>View in Detail</kbd>](docs/decisions.md#choosing-the-live-interviewer)

<details>
<summary><strong>Minimal thinking for live replies</strong></summary>

I tested `minimal` and `low` on the same 18 conversation histories to see whether better questions justified the wait.<br>
I kept `minimal` for speed. I measured the difference on 3.5 Flash-Lite and carried that setting over to 3.1.

- **Advantage** · On 3.5, median sentence time fell from 2.15 s with `low` to 0.50 s with `minimal`.
- **Trade-off** · The reviewer rated 8 of 18 replies useful with `minimal`, compared with 11 with `low`.

[<kbd>View in Detail</kbd>](docs/decisions.md#minimal-thinking-for-live-replies)

</details>

<details>
<summary><strong>ElevenLabs Dialogue for live speech</strong></summary>

I wanted Eleven v4 Turbo because it lets me specify Lingala for each spoken question.<br>
I chose the Dialogue WebSocket because Pipecat 1.19.0’s standard ElevenLabs WebSocket cannot serve v4.

- **Advantage** · I can stream new questions with v4’s explicit Lingala setting.
- **Trade-off** · The account needs Dialogue access. I haven’t verified comparable sound or latency over HTTP.

[<kbd>View in Detail</kbd>](docs/decisions.md#elevenlabs-dialogue-for-live-speech)

</details>

### Interview orchestration

#### Pipecat Flows with explicit participation rules

I chose Pipecat Flows to manage the four interview stages within the live voice session.<br>
Python checks consent, age and withdrawal so I can test who proceeds without relying on Gemini’s judgment.

- **Advantage** · “Yes, I’m 25” clears both checks in one turn. “Yes” alone prompts an age check.
- **Trade-off** · Rules need maintenance in both languages. One polite request to finish went undetected in testing.

[<kbd>View in Detail</kbd>](docs/decisions.md#pipecat-flows-with-explicit-participation-rules)

<details>
<summary><strong>One conversation history across all four stages</strong></summary>

I keep one history because callers sometimes answer a later question during screening.<br>
I label older turns by speaker and keep the latest exchange verbatim so a short answer stays tied to its question.

- **Advantage** · Gemini can revisit a detail volunteered early, such as bus fare mentioned during the age check.
- **Trade-off** · Longer requests cost more. The interviewer still forgot a bus route in a five-minute test.

[<kbd>View in Detail</kbd>](docs/decisions.md#one-conversation-history-across-all-four-stages)

</details>

<details>
<summary><strong>Fixed screening lines and live research questions</strong></summary>

An early greeting translated as a claim that the interviewer was a student. I fixed six lines for screening, clarification, silence and closing.<br>
Gemini still writes every research question from the conversation, including follow-ups after corrections.

- **Advantage** · Callers hear consistent consent wording and can steer follow-ups with unexpected answers.
- **Trade-off** · Generated questions can lead. On [turn 6 of the longer call](examples/current/transcript.md), Bill suggested distance might prevent vaccination before Jessica said so.

[<kbd>View in Detail</kbd>](docs/decisions.md#fixed-screening-lines-and-live-research-questions)

</details>

<details>
<summary><strong>Shared history without a separate note writer</strong></summary>

I tested a second model that summarized answers, corrections and open questions in the background.<br>
I kept the conversation itself as the interviewer’s memory because the notes could lag a correction by one turn.

- **Advantage** · Leaving it out saved 50 model requests over 60 follow-ups.
- **Trade-off** · With the same topic guide, reviewers rated 43 and 46 questions useful with notes, versus 37 and 34 without.

[<kbd>View in Detail</kbd>](docs/decisions.md#use-shared-history-without-a-separate-note-writer)

</details>

### Real-time conversation

#### Wait through unfinished answers

Pipecat doesn’t list Lingala for Smart Turn v3.2. I still tested it against a one-second wait after Silero detects silence.<br>
I kept the timer and added 1.25 seconds after “mais” or “kasi” (but) to let the caller finish the thought.

- **Advantage** · The timer kept all 17 mixed-language answers intact. Smart Turn alone split 13 early, including the aunt correction.
- **Trade-off** · A complete answer still costs about 1.2 seconds of waiting, including Silero’s silence threshold.

[<kbd>View in Detail</kbd>](docs/decisions.md#a-one-second-pause-with-extra-time-for-unfinished-answers)

#### Draft during a pause and confirm before speaking

I let Gemini draft a follow-up during a pause so the caller can keep thinking while generation starts.<br>
If speech resumes, the agent cancels the draft. It only speaks a draft that matches the completed turn.

- **Advantage** · On 12 reused drafts across two calls, generation started a median 684 ms early.
- **Trade-off** · Discarded drafts still consume tokens.

[<kbd>View in Detail</kbd>](docs/decisions.md#draft-during-the-pause-and-confirm-before-speaking)

#### Lower the volume before stopping playback

A brief acknowledgment can sound like an interruption. The agent lowers playback to 25% of its usual amplitude while it listens.<br>
A recognized correction like “te” (no) can stop playback. Sustained speech can also stop it after 550 ms.

- **Advantage** · Noise and a brief “oui, oui” left the greeting playing. A spoken correction stopped a later question.
- **Trade-off** · The caller can hear both voices while the agent decides whether to stop.

[<kbd>View in Detail</kbd>](docs/decisions.md#lower-the-volume-before-stopping-playback)

<details>
<summary><strong>One model writes the spoken follow-up</strong></summary>

I tested a fast model that acknowledged the answer while a second model wrote the question.<br>
I kept one writer. An automated reviewer rated all nine completed questions useful alone, but only four with the acknowledgment attached.

- **Advantage** · A single writer avoids claiming to understand an answer just before asking for clarification.
- **Trade-off** · Slow questions leave silence. A well-timed acknowledgment could cover some of that wait.

[<kbd>View in Detail</kbd>](docs/decisions.md#one-model-writes-the-spoken-follow-up) · [Two-model study](docs/two-model-study.md)

</details>

### Evaluation and reliability

#### Replay a prerecorded caller over WebRTC

I don’t speak Lingala, so I saved each synthetic answer with its intended English meaning for comparison.<br>
The harness sends only audio over WebRTC. It can interrupt mid-question while the agent transcribes and responds live.

- **Advantage** · I can repeat an interruption at the same point while exercising the full voice pipeline.
- **Trade-off** · A fixed answer can miss an unexpected question. The browser client allows unscripted replies.

[<kbd>View in Detail</kbd>](docs/decisions.md#replay-a-prerecorded-caller-over-webrtc)

<details>
<summary><strong>Keep English translations separate from interview decisions</strong></summary>

I use the original transcript for screening and follow-ups so a translation error can’t change who qualifies.<br>
A background task translates both speakers for review while the interview continues.

- **Advantage** · In one call the caption said 15, but the transcript and age check correctly used 25.
- **Trade-off** · Translations can fail or arrive out of order. Each carries a turn number.

[<kbd>View in Detail</kbd>](docs/decisions.md#keep-english-translation-separate-from-interview-decisions)

</details>

<details>
<summary><strong>Require source turns for each finding</strong></summary>

I require Gemini to cite caller turns because a later correction can change the meaning of an earlier answer.<br>
After hangup, a second request checks each proposed finding against those turns and any later corrections.

- **Advantage** · Reviewers can trace the fever finding to both the initial answer and the correction.
- **Trade-off** · Verification costs another request and can discard valid findings. The transcript survives a failed check.

[<kbd>View in Detail</kbd>](docs/decisions.md#require-source-turns-for-each-post-call-finding)

</details>

## Run locally

Use Docker Desktop or Docker Engine with Compose 2.24+ and default networking. Run these commands from the project root. The first build downloads dependencies.

### Offline tests

No API keys required. The tests run without network access and print `OK` on success.

```sh
docker compose run --rm --build tests
```

### Live call setup

Copy the template once, then add both keys to your private `.env`. Live calls incur API charges. Use fictional answers only.

```sh
cp .env.example .env
```

| Variable | Where to get it | Access needed |
| --- | --- | --- |
| `GOOGLE_API_KEY` | [Google AI Studio](https://aistudio.google.com/apikey) | Gemini Developer API |
| `ELEVENLABS_API_KEY` | [ElevenLabs](https://elevenlabs.io/app/developers/api-keys) | Speech to Text and Text to Dialogue |

The [template](.env.example) sets Bill as the interviewer. No Google Cloud login is required.

### Prerecorded caller

```sh
docker compose run --rm --build harness
```

Docker starts the agent, connects a WebRTC test caller and records silently. Follow the English translations in the terminal. The default `turn-taking` scenario tests pauses and interruptions. Choose [`sample`](docs/harness.md#scenarios) for the longer call’s ten inputs. The short recording has no bundled scenario.

[Hear both voices live on the host](docs/harness.md#run-on-the-host)

### Browser call

```sh
docker compose up --build agent
```

Open [Pipecat’s browser client](http://localhost:7860/client/), allow microphone access and click **Connect**. Use headphones. If the harness already started the agent, open the client after the test ends. Run one call at a time.

### Review and stop

After hangup, open `outputs/interviews/<call_id>.json`. Find the path in the agent logs under `RECORD`. Harness runs also save audio and a review in `outputs/harness-<timestamp>/`.

```sh
docker compose logs agent
docker compose down
```

[Review a call](docs/harness.md#review-a-call) · [Troubleshooting](docs/harness.md#connection-checks) · [Optional settings](docs/harness.md#optional-settings)

## Testing and evaluation

Offline tests cover screening, turn handling and saved records. The WebRTC harness checks the audio the caller receives. In separate simulations, callers respond to the actual question so I can [evaluate follow-ups](docs/follow-up-review.md#were-the-questions-better).

### What the call record shows

Both records include stage changes, transcripts, timings and findings linked to caller turns. The [short record](examples/short/call.json) marks its findings `partial`. Verification kept the aunt correction and discarded another finding. The [longer record](examples/current/call.json) contains four findings.

| Measurement | 1:06 · 4 replies | 2:22 · 10 replies |
| --- | ---: | ---: |
| Median caller wait | 1.73 s | 1.82 s |
| Caller wait, 90th percentile | 3.14 s | 1.94 s |
| Slowest reply | 3.14 s | 2.44 s |
| Median server latency | 1.62 s | 1.54 s |
| Interruption clip start to playback-stop event | 0.83 s | 0.93 s |

The [harness](docs/decisions.md#replay-a-prerecorded-caller-over-webrtc) measures from clip end to first received speech. The server measures from estimated caller silence to outgoing speech. Both exclude speaker buffering.

## Known limitations

- **Lingala transcription.** On [turn 5 of the longer call](docs/follow-up-review.md#listen-for-three-moments), Scribe garbled a request for clearer explanations. Gemini asked the caller to repeat herself, but the final summary missed the request.
- **Follow-up quality.** On [turn 8](examples/current/transcript.md), Scribe captured “le centre ferme” (the centre closes), yet Gemini asked about opening. In an [earlier Gemini 3.5 test](docs/follow-up-review.md#where-meaning-is-lost), an automated reviewer rated more English replies useful than Lingala replies.
- **Speed and reasoning.** I chose Gemini 3.1 Flash-Lite with `minimal` thinking to keep pauses short. In a [separate 3.5 test](docs/decisions.md#minimal-thinking-for-live-replies), the reviewer rated 11 of 18 replies useful with more reasoning, up from 8. The median wait for a usable sentence rose by 1.65 seconds.
- **Memory in longer interviews.** Even with the full history, the agent can repeat questions or [assume a decision the caller never made](docs/follow-up-review.md#were-the-questions-better). It forgot a bus route in an [earlier five-minute call](docs/evaluation.md#longer-conversation-and-interruptions).
- **Turn-taking and interruptions.** The agent waits longer after “mais” (but), yet a pause after “Mbote” (hello) [split one answer in two](docs/decisions.md#a-one-second-pause-with-extra-time-for-unfinished-answers). The agent lowers its voice while it distinguishes “oui, oui” from an interruption. Both voices can [overlap for about a second](docs/follow-up-review.md#what-the-caller-waited-for).
- **Synthetic callers and language review.** When Gemini asked for a repeat on turn 5, the prerecorded caller moved on. I also tested [simulated callers that adapt](docs/follow-up-review.md#were-the-questions-better), but automated reviewers can share the interviewer’s language biases. No fluent speaker has verified pronunciation, translations or consent wording.

**Before field use** · The agent can miss indirect refusals. When it detects [withdrawal](docs/decisions.md#ending-the-call), it omits research text from the server JSON. Logs, recordings and providers may still retain speech. Microphone echo and unreliable networks remain untested.

## Further documentation

- [Engineering decisions and alternatives](docs/decisions.md)
- [Testing and configuration guide](docs/harness.md)
- [Current evaluation and limitations](docs/follow-up-review.md)
- [Earlier model and architecture experiments](docs/evaluation.md)
- [Parallel acknowledgment and follow-up experiment](docs/two-model-study.md)
