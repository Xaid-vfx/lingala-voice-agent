# A voice interview in Lingala

This Python agent runs locally in Docker. It asks whether the caller wants to participate, checks that they’re at least 18, then asks open-ended questions about vaccination. The caller can switch between Lingala and French, interrupt, skip a question or end the interview. For eligible interviews with consent, the agent saves a transcript, findings linked to the caller’s words and response times.

[Listen to a call](#listen-to-a-sample) · [Architecture](#architecture) · [Run locally](#run-locally) · [Test scenarios](docs/harness.md#scenarios) · [Design choices](#design-choices) · [Example record](examples/current/call.json) · [Evaluation](docs/follow-up-review.md)

## Listen to a sample

I don’t speak Lingala, so I needed a way to tell whether the interviewer understood a correction. Lingala is a low-resource language, and the human recordings I found covered other topics. For this exercise I prerecorded a synthetic caller’s answers and kept their intended meanings in English. The interviewer only received the audio.

[Listen to the 2 min 22 s call](examples/current/conversation.mp3) · [Follow along in English](examples/current/transcript.md) · [Inspect the JSON](examples/current/call.json) · [Compare timings](examples/current/timing.csv)

At about 43 seconds Jessica interrupts Bill. The fever happened to her aunt. Listen for “tante” in Bill’s next question, then check the first finding against caller turns 3 and 4. On turn 5 the recognizer loses a request for clearer information and Bill asks for a repeat. On turn 8 Bill confuses opening and closing. The [review](docs/follow-up-review.md) traces each error.

The greeting, consent and age prompts, silence check and goodbye have fixed wording. The interviewer generates every research question live. The English transcript separates the script from what the recognizer heard. No fluent speaker has verified the translations, pronunciation or consent wording.

## Architecture

A browser or a test program connects to the agent over WebRTC, which carries audio in both directions. Pipecat connects the speech services to the interviewer. Pipecat Flows tracks the stage of the call, and the application decides whether to ask a question, clarify an answer or close the call.

| Job | Default model | What it does |
| --- | --- | --- |
| Detect speech | Silero VAD | Reports when speech starts and goes quiet. |
| Speech to text | ElevenLabs Scribe v3 Live | Transcribes the caller’s Lingala and French as they speak. |
| Large language model (LLM) | Gemini 3.1 Flash-Lite, minimal thinking | Reads the conversation and writes the next question in Lingala. |
| Text to speech | Eleven v4 Turbo via ElevenLabs Dialogue | Turns the interviewer’s words into audio. |

[![The caller connects through WebRTC. Pipecat handles audio, the four interview stages and the check before a draft can be spoken.](docs/architecture.png)](docs/architecture.png)

[Full-size PNG](docs/architecture.png) · [Vector SVG](docs/architecture.svg) · [Editable Excalidraw](docs/architecture.excalidraw)

## Run locally

| What you want to try | What you need |
| --- | --- |
| [Listen to a recorded interview](#listen-to-a-sample) and inspect the [JSON record](examples/current/call.json) | A browser only |
| [Run the automated tests](#offline-tests) | Docker, no keys |
| [Test the live agent with recorded caller audio](#prerecorded-caller) | Docker and two API keys |
| [Speak to the live Pipecat agent](#browser-call) | Docker, both keys, a browser and a microphone |
| [Hear both sides of a harness call live](docs/harness.md#run-on-the-host) | Python 3.12, audio libraries and both keys |

For Docker, use Docker Desktop or Docker Engine with Compose 2.24+. Leave networking at its defaults. Run commands from the project root. The first build downloads dependencies.

### Offline tests

I test consent, eligibility, withdrawal, turn-taking and call records offline so I can catch changes in the agent’s behaviour without spending API credits. The [live harness](#prerecorded-caller) replays the same audio to check how speech recognition and interruptions work across the full pipeline. I [evaluate follow-ups separately](docs/follow-up-review.md) because a call can pass every timing check and still miss what the caller meant.

```sh
docker compose run --rm --build tests
```

The tests run with networking disabled. Look for `OK` at the end.

### Live call setup

Copy the [example environment](.env.example) once, then edit `.env`.

```sh
cp .env.example .env
```

- [Create a Gemini key in Google AI Studio](https://aistudio.google.com/apikey) and set `GOOGLE_API_KEY`. The agent runs without a Google Cloud login.
- [Create an ElevenLabs key](https://elevenlabs.io/app/developers/api-keys) and set `ELEVENLABS_API_KEY`. Grant access to **Speech to Text** for live Scribe transcription and **Text to Dialogue** for the agent’s voice. The example uses Bill. Change `TTS_VOICE_ID` if you use a different voice.

Live calls use billable APIs. Use synthetic answers only. Keep `.env` private. Only the agent container receives the keys. After editing settings, run `docker compose down` and start again.

### Prerecorded caller

Start here to test interruptions without speaking Lingala. Compose starts the Pipecat agent and connects the harness over WebRTC. The caller plays fixed audio clips. The agent transcribes them and generates follow-ups live.

```sh
docker compose run --rm --build harness
```

Watch the English translations in the terminal. Docker records both sides silently. Check that noise and a brief “oui, oui” leave the greeting playing, then look for a stop event when the caller interrupts to correct who had a fever. Check whether the next question reflects the correction.

For Jessica’s ten-answer interview, run the following command after the first call ends.

```sh
docker compose run --rm --build harness python harness.py run --mute --scenario sample
```

Replace `sample` with any [scenario](docs/harness.md#scenarios) to run it separately.

| Scenario | What to check |
| --- | --- |
| `turn-taking` (Docker default) | Noise, interruptions, pauses and hangup |
| `sample` | Ten answers including the correction about the aunt |
| `conversation` | Consent and age in one answer, then a spoken correction |
| `code-switching` | French and Lingala in the same sentence |
| `interview-flow` | Out-of-order answers and follow-ups about access |
| `interview-meaning` | Multiple topics, a change of mind and negation |

### Browser call

Start the agent on its own. If the harness already started it, leave it running and open the client directly.

```sh
docker compose up --build agent
```

Open [Pipecat’s browser client](http://localhost:7860/client/), allow microphone access and click **Connect**. Use headphones. Try declining consent in one call. In another, give consent and an adult age together, interrupt a follow-up to correct a detail, then ask to stop. Listen for the goodbye and automatic disconnect. Run one call at a time.

### Review and stop

After hangup, look for `RECORD` in the agent logs. If the agent is running in the foreground, use a second terminal.

```sh
docker compose logs agent
```

Open `outputs/interviews/<call_id>.json` for the call record. Harness calls also save `review.md`, `report.json`, `caller.wav` and `agent.wav` in `outputs/harness-<timestamp>/`. See [how to review a call](docs/harness.md#review-a-call).

When you finish testing, stop the agent. The files in `outputs/` stay on your machine.

```sh
docker compose down
```

If startup fails, use `docker compose ps -a` and the agent logs to check for missing settings or port conflicts. A live call checks provider permissions and quota. See [connection checks](docs/harness.md#connection-checks) and [optional settings](docs/harness.md#optional-settings).

## What the call record shows

For a test call, match `outputs/interviews/<call_id>.json` with `outputs/harness-<timestamp>/report.json` by `call_id`. Compare `interview_summary.findings` with `transcript` and the recordings. An interruption can leave more text in the record than the caller actually heard.

The [latest review](docs/follow-up-review.md) compares the new interviewer with the previous version. These Docker tests used the two API keys and default networking. Wait time runs from the end of the caller clip to the first received speech. Both calls delivered the goodbye before disconnecting.

| Scenario | Replies | Median wait | Slowest | Observations |
| --- | ---: | ---: | ---: | --- |
| Sample | 10 | 1.82 s | 2.44 s | Stop event at 0.93 s. The question names the aunt, and the record cites the correction. |
| Turn-taking | 6 | 1.69 s | 2.26 s | Noise and “oui, oui” left the greeting playing. The correction stopped playback in 1.02 s. The greeting and consent split internally with no early reply. |

**Limits.** These are local WebRTC runs with synthetic audio. The test browser used a simulated microphone. Real microphone quality, packet loss and accuracy in the field remain unverified. Use fictional answers only. Logs, recordings and providers can retain speech even when the server omits it from the JSON.

## Design choices

Each heading opens the matching section in [the decision notes](docs/decisions.md). The [interview review](docs/follow-up-review.md) covers the current agent. The [earlier evaluation](docs/evaluation.md) covers the alternatives I tested.

### [Separate speech recognition, interviewing and synthesis](docs/decisions.md#separate-speech-recognition-interviewing-and-synthesis)

I chose a cascade over a single speech-to-speech model so I could control the interview flow and choose each model independently. I later chose [Pipecat Flows](https://docs.pipecat.ai/pipecat/flows/introduction) for screening and closing. Flows requires a text model with function calling and doesn’t support Gemini Live or OpenAI Realtime.

- **Advantage** · I could keep the ElevenLabs voice I liked while comparing recognizers on identical recordings and interviewers on identical transcripts.
- **Trade-off** · Each handoff can add delay. I didn’t run a matched speech-to-speech test to measure the difference.

[<kbd>View in Detail</kbd>](docs/decisions.md#separate-speech-recognition-interviewing-and-synthesis)

### [ElevenLabs Scribe v3 Live for Lingala and French](docs/decisions.md#elevenlabs-scribe-v3-live-for-lingala-and-french)

I tested two Scribe configurations and Gemini Transcribe. I kept Scribe with Lingala as the primary language and French and English as hints. Alongside speed, I prioritized the caller’s right to stop. When I replayed the same request to finish in two voices, the exit rule caught both Scribe transcripts and missed both Gemini transcripts.

- **Advantage** · Across 58 clips, median time from the end-of-speech signal to final text was 323 ms with Scribe and 484 ms with Gemini Transcribe.
- **Trade-off** · On 13 synthetic clips that switched languages mid-sentence, Scribe’s word error rate was 15.8% versus Gemini’s 4.4%.

[<kbd>View in Detail</kbd>](docs/decisions.md#elevenlabs-scribe-v3-live-for-lingala-and-french)

### [Gemini 3.1 Flash-Lite for the interview](docs/decisions.md#choosing-the-live-interviewer)

I compared 3.1 and 3.5 with the same instructions and the API key setup a reviewer would use. I chose 3.1 for the shorter wait and checked the questions across full conversations as well.

- **Advantage** · On 16 matched histories the median wait for a usable sentence fell from 1,418 ms to 736 ms. The first reviewer rated 39 of 60 follow-ups useful for each model in the initial adaptive study.
- **Trade-off** · On those 16 histories the automated reviewer flagged five unsupported assumptions with 3.1 and one with 3.5. Across 100 questions, 3.1 also elicited fewer new details than 3.5 with the revised prompt, 69 versus 76. See the [full comparison](docs/follow-up-review.md#were-the-questions-better).

[<kbd>View in Detail</kbd>](docs/decisions.md#choosing-the-live-interviewer)

### [Minimal thinking for live replies](docs/decisions.md#minimal-thinking-for-live-replies)

I tested Gemini 3.5 Flash-Lite’s `minimal` and `low` settings on the same 18 conversation histories. I kept `minimal` when switching to 3.1. The numbers below are from the earlier 3.5 comparison.

- **Advantage** · Median time to the first usable sentence fell from 2.15 seconds with `low` to 0.50 seconds with `minimal`.
- **Trade-off** · The [automated reviewer](docs/evaluation.md#how-i-compared-interviewers) rated 8 of 18 replies useful with `minimal`, compared with 11 of 18 with `low`.

[<kbd>View in Detail</kbd>](docs/decisions.md#minimal-thinking-for-live-replies)

### [ElevenLabs Dialogue for live speech](docs/decisions.md#elevenlabs-dialogue-for-live-speech)

I wanted Eleven v4 Turbo’s explicit Lingala setting. Pipecat’s standard ElevenLabs text-to-speech WebSocket can’t serve v4 in this version. I chose the Dialogue WebSocket for live questions and kept HTTP as a manual fallback.

- **Advantage** · I can stream new questions in Lingala using Bill’s voice. I tried three voices and chose Bill because I could easily distinguish him from Jessica, the prerecorded caller.
- **Trade-off** · Reviewers need Dialogue access to reproduce that setup. The HTTP fallback needs a compatible model and voice, and I haven’t verified equivalent sound or latency.

[<kbd>View in Detail</kbd>](docs/decisions.md#elevenlabs-dialogue-for-live-speech)

### [Pipecat Flows with explicit participation rules](docs/decisions.md#pipecat-flows-with-explicit-participation-rules)

Leaving screening to the prompt would let Gemini decide who could participate. A custom state machine would need its own integration with the voice session. I chose Pipecat Flows to track the four stages and wrote the transition rules in Python so I could test them directly.

- **Advantage** · I can test that “Yes” confirms consent alone, while “Yes, I’m 25” clears both checks without a second question.
- **Trade-off** · I have to maintain those rules in both languages. One polite request to finish still slipped through in the [screening and exit tests](docs/decisions.md#ending-the-call).

[<kbd>View in Detail</kbd>](docs/decisions.md#pipecat-flows-with-explicit-participation-rules)

### [One conversation history across all four stages](docs/decisions.md#one-conversation-history-across-all-four-stages)

I considered resetting the history after screening and tested keeping only the last two exchanges. I kept the full conversation because callers can volunteer an answer several questions early. I label older turns by speaker and keep the latest exchange verbatim.

- **Advantage** · If the caller mentions bus fare while giving their age, Gemini can use that detail later when asking about access to care.
- **Trade-off** · Each request carries more text. Full history still doesn’t guarantee recall. The interviewer forgot a bus route in a longer call.

[<kbd>View in Detail</kbd>](docs/decisions.md#one-conversation-history-across-all-four-stages)

### [Fixed screening lines and live research questions](docs/decisions.md#fixed-screening-lines-and-live-research-questions)

I tried generating every line and also tried prepared follow-ups for familiar corrections. I kept six fixed lines so callers hear consistent wording during screening, a silence check and closing. Gemini writes every research question so it can follow an unexpected answer.

- **Advantage** · If a caller volunteers that they trust the nurses but take two buses to the clinic, Gemini can explore the trip without asking about trust again.
- **Trade-off** · Generated questions can introduce assumptions. In [turn 6](examples/current/transcript.md), the caller mentioned distance and the interviewer suggested it might prevent them from getting vaccinated.

[<kbd>View in Detail</kbd>](docs/decisions.md#fixed-screening-lines-and-live-research-questions)

### [A one-second pause with extra time for unfinished answers](docs/decisions.md#a-one-second-pause-with-extra-time-for-unfinished-answers)

Pipecat doesn’t list Lingala among Smart Turn v3.2’s supported languages. I still tested it on Lingala/French answers and kept the one-second wait after Silero detects silence, with extra time after “mais” or “kasi” (but).

- **Advantage** · In the replays, the timer kept more answers intact when callers paused mid-sentence.
- **Trade-off** · Even a short, complete answer gets the full one-second wait.

[<kbd>View in Detail</kbd>](docs/decisions.md#a-one-second-pause-with-extra-time-for-unfinished-answers)

### [Draft during the pause and confirm before speaking](docs/decisions.md#draft-during-the-pause-and-confirm-before-speaking)

I tested waiting for the caller to finish before starting Gemini. To use some of that waiting time, I now let Gemini draft during a pause. The agent speaks the draft only if the final turn matches what Gemini saw.

- **Advantage** · In two Docker calls, Gemini got a median head start of 684 ms on the 12 drafts the agent reused.
- **Trade-off** · When the caller continues, the agent discards the draft. I still pay for tokens already generated.

[<kbd>View in Detail</kbd>](docs/decisions.md#draft-during-the-pause-and-confirm-before-speaking)

### [One model writes the spoken follow-up](docs/decisions.md#one-model-writes-the-spoken-follow-up)

I tried two models in parallel. One acknowledged the caller while the other wrote the question. I kept one interviewer because the acknowledgment could arrive too late or sound like agreement.

- **Advantage** · Bill can ask as soon as the question is ready and the caller has finished. In the [timing estimate](docs/two-model-study.md#when-could-bill-start-speaking), the question was ready before the acknowledgment could go to speech synthesis on 5 of 15 turns.
- **Trade-off** · On a slow turn the caller hears silence. A short acknowledgment can cover some of that wait when the timing works. [Compare the pauses](docs/two-model-study.md#pause-between-the-two-phrases).

[<kbd>View in Detail</kbd>](docs/decisions.md#one-model-writes-the-spoken-follow-up)

### [Use shared history without a separate note writer](docs/decisions.md#use-shared-history-without-a-separate-note-writer)

I tested a second model request that summarized answers, corrections and open questions. I left it out because its notes could arrive a turn too late to help with an immediate correction.

- **Advantage** · Omitting the note writer saved 50 model requests across 60 follow-ups in the experiment.
- **Trade-off** · With the same topic guide, both automated reviewers rated fewer follow-ups useful without notes. Their counts fell from 43 to 37 and from 46 to 34 out of 60.

[<kbd>View in Detail</kbd>](docs/decisions.md#use-shared-history-without-a-separate-note-writer)

### [Lower the volume before stopping playback](docs/decisions.md#lower-the-volume-before-stopping-playback)

Stopping at the first sign of speech can cut a question short when the caller is just acknowledging it. I lower the volume first, then stop playback on a correction like “te” (no), other meaningful words or sustained speech.

- **Advantage** · A brief “oui, oui” and a burst of background noise both left the greeting playing in the audio test.
- **Trade-off** · A caller making a correction can hear both voices overlap. In two Docker calls, the playback stop event arrived 1.04 and 1.05 seconds after the interrupting clip began.

[<kbd>View in Detail</kbd>](docs/decisions.md#lower-the-volume-before-stopping-playback)

### [Replay a prerecorded caller over WebRTC](docs/decisions.md#replay-a-prerecorded-caller-over-webrtc)

I chose prerecorded answers because an adaptive AI caller could give a different answer on every run. Since I don’t speak Lingala, I wanted to know what each clip was meant to say in English so I could compare it with what the agent heard and how it responded.

The harness sends the clips over WebRTC. It normally waits for the agent to finish speaking. To test an interruption, it plays the next clip while the agent is still talking. The agent transcribes the audio and generates follow-ups live.

- **Advantage** · I can repeat an interruption at the same point in a question and measure when the caller receives the next reply.
- **Trade-off** · The caller follows a fixed script, so an answer can sound unrelated to an unexpected follow-up. Use the [browser client](#browser-call) to try an unscripted conversation.

[<kbd>View in Detail</kbd>](docs/decisions.md#replay-a-prerecorded-caller-over-webrtc)

### [Keep English translation separate from interview decisions](docs/decisions.md#keep-english-translation-separate-from-interview-decisions)

Translating each answer into English first would make the caller wait for the translation. I use the original transcript for screening and follow-ups while a separate task translates both speakers for review.

- **Advantage** · Translation errors can’t change eligibility. In a Docker call, the caption said 15 while the transcript and age check both said 25.
- **Trade-off** · Captions can arrive late or out of order. I label each one with its turn number.

[<kbd>View in Detail</kbd>](docs/decisions.md#keep-english-translation-separate-from-interview-decisions)

### [Require source turns for each post-call finding](docs/decisions.md#require-source-turns-for-each-post-call-finding)

A free-form summary can preserve an answer the caller later corrected. I save the transcript first, then ask Gemini for findings with turn numbers. I require both sides of a correction across an interruption. A separate call after hangup checks what the cited words support.

- **Advantage** · A reviewer can trace the fever story to both the original statement and the correction in [turns 3 and 4](examples/current/transcript.md).
- **Trade-off** · The extra check costs another request and can exclude a valid finding. If the check fails, the transcript survives and the findings are withheld.

[<kbd>View in Detail</kbd>](docs/decisions.md#require-source-turns-for-each-post-call-finding)
