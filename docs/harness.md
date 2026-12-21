# Testing the interview

[Run the agent](../README.md#run-locally) · [Scenarios](#scenarios) · [Read a call record](#review-a-call) · [Optional settings](#optional-settings)

The harness plays prerecorded answers into the agent over WebRTC. It records both sides and checks what the caller actually receives. You can [review both recorded calls](../README.md#sample-calls) without keys. The `sample` scenario reuses the ten caller clips from the longer call. The short recording uses a separate four-answer script.

## Run

From the project root, run the offline tests first. Docker needs internet access for the initial build. The tests themselves run without networking or keys.

```sh
docker compose run --rm --build tests
```

For a live call, [configure the two API keys](../README.md#live-call-setup). The agent makes billable requests. Compose starts the agent automatically and waits for the Pipecat client to load before running the harness. Both services share a network inside Docker. The harness reuses saved caller audio and receives no API keys.

```sh
docker compose run --rm --build harness
```

Docker records the call silently. Follow the English translations in the harness terminal. After hangup, check `docker compose logs agent` for the final `RECORD` path. Run `docker compose down` when you finish testing.

## Scenarios

The default Docker command runs `turn-taking`. To play another scenario, substitute its name for `sample` below.

```sh
docker compose run --rm --build harness python harness.py run --mute --scenario sample
```

| Scenario | What to check |
| --- | --- |
| [turn-taking](#turn-taking-regression) | Noise, brief agreement, interruptions, two pauses and hangup |
| [sample](../fixtures/sample.json) | Ten caller turns with Jessica, including the aunt correction |
| [conversation](../fixtures/conversation.json) | Six answers, including consent and age together, then a correction during speech |
| [code-switching](#french-and-lingala-in-one-sentence) | Lingala and French within the same answer |
| [interview-flow](#interview-flow) | Early answers, a correction and follow-ups about access |
| [interview-meaning](../fixtures/interview_meaning.json) | Two topics in one answer, a change of mind and a negation |

## Run on the host

For audible playback, install Python 3.12, PortAudio and libsndfile. On macOS, use `brew install portaudio libsndfile`. Use the same `.env` as Docker. Run from the project root.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest discover
python -m app.bot -t webrtc --host 127.0.0.1 --port 7860
```

In a second terminal, activate the same environment and start the harness. Use just one agent process on port 7860.

```sh
source .venv/bin/activate
python harness.py run --scenario sample
```

The host harness plays both speakers through your current audio output. It never opens the microphone. Use `python harness.py run --list-devices` to list outputs and `--output-device 2` to choose device 2 if that is your headset. Use `--mute` for a silent run or `--no-gloss` to hide English in this terminal. Without a scenario, the host command runs `conversation`.

## Review a call

Match the harness and server files by `call_id`.

| File | What to look for |
| --- | --- |
| `outputs/harness-<timestamp>/review.md` | Intended answers, recognized words, English translations, replies and timing |
| `report.json` in the same directory | Input hashes, turn events, interruption checks, errors and latency measurements |
| `caller.wav` and `agent.wav` | Sent and received audio. Check the track start times in the report before aligning them. |
| `outputs/interviews/<call_id>.json` | Stage transitions, transcript, timings, end reason and [findings with source turns](decisions.md#require-source-turns-for-each-post-call-finding) |

Start with the caller’s own words. Compare the script with the recognized text, then read the question the agent asked. A fixed recording can miss the question that just played. English captions can also be wrong. The character difference ignores spacing, punctuation and accents. It compares recognition with the intended script and cannot verify what the synthetic voice pronounced.

A completed run still needs review. For a real example, see [what to listen for](follow-up-review.md#listen-for-three-moments). No fluent reviewer has verified the language. Use synthetic inputs only. [Withdrawal](decisions.md#ending-the-call) suppresses the research text in the server record. Logs, harness recordings and provider requests can still contain speech.

## Turn-taking regression

The default Docker run checks these events and returns a failure status if a check fails.

- A short noise burst and “oui, oui” leave the greeting playing.
- A correction overlaps audible speech. An interruption precedes the playback stop, which must arrive within 1.2 seconds of clip start. After a 250 ms allowance for queued audio, the old reply must stay quiet while the caller continues.
- A 600 ms gap within a French sentence and a 1.65 second pause after “mais” each stay inside one caller turn.
- The harness receives goodbye audio and the server closes the WebRTC connection.

These are [controlled pauses](decisions.md#a-one-second-pause-with-extra-time-for-unfinished-answers) made with silent samples. Packet loss and microphone echo need separate tests. A canceled draft alone cannot demonstrate [interruption handling](decisions.md#lower-the-volume-before-stopping-playback).

## French and Lingala in one sentence

Listen for the caller’s age, a correction about their brother, and trust in nurses despite the distance to the hospital. Check whether each detail survived transcription before evaluating the next question.

To compare Scribe settings with identical audio on the host, run this optional probe from the project root. It uses paid speech recognition only.

```sh
python -m scripts.probe_code_switching baseline lingala_french auto_bilingual interview_terms
```

Results go to `outputs/stt-profiles-<timestamp>.json`. The [broader recognition comparison](decisions.md#elevenlabs-scribe-v3-live-for-lingala-and-french) used additional clips and Gemini Transcribe.

## Interview flow

In `interview-flow`, check whether the interviewer remembers travel cost and trust volunteered during screening. Listen for the correction about who experienced the fever, then check for a new question about work and clinic hours.

In `interview-meaning`, check whether the interviewer follows a change from trust to distrust and distinguishes lack of time from fear. For the split phrase `Na banga ka mangwelete`, the app repairs word boundaries for translation and topic tags. The record retains the recognized words and the separate `translation_source`. The interviewer sees the original transcript.

## Latency replay

Run `turn-taking` twice with the same clip hashes. Change only `INTERVIEW_PREFETCH` between runs. Restart the agent after editing `.env`.

Compare `caller_end_to_received_audio_ms` for the wait from clip end to first received speech. The field `caller_end_to_agent_start_ms` measures a client event that can arrive at a different time. For barge-in, use `observed_stop_delay_ms` from the start of the interrupting clip. None of these measures sound at a physical speaker. [Drafting during a pause](decisions.md#draft-during-the-pause-and-confirm-before-speaking) overlaps model time with the turn wait, so adding all stage durations can overstate the delay.

## Optional settings

The [example environment](../.env.example) covers the normal run. Add overrides to `.env` and recreate the agent with `docker compose up --build --force-recreate agent`. The full defaults live in [app/config.py](../app/config.py).

| Setting | Default and alternatives |
| --- | --- |
| Speech recognition | `STT_PROVIDER=elevenlabs`, `STT_MODEL=scribe_v3_live`. For Gemini set both `STT_PROVIDER=gemini` and `STT_MODEL=gemini-transcribe-live-1`. |
| Language hints | `STT_LANGUAGE=ln`, `STT_SECONDARY_LANGUAGES=fr,en`, `STT_KEYTERMS_PROFILE=interview`. Try `auto` for the primary language or `general` for the earlier vocabulary. |
| Interviewer | `LLM_MODEL=gemini-3.1-flash-lite`, `INTERVIEW_RESPONSE_STYLE=short`. Use `standard` for less constrained replies. |
| Hosted Gemma | For synthetic comparisons only, set `LLM_MODEL=gemma4` and `SARVAM_API_KEY`. This sends interview text and drafts to Sarvam. Keep Google access for translation and extraction. |
| Voice | `TTS_PROVIDER=elevenlabs_dialogue`, `TTS_MODEL=eleven_v4_turbo`. Without Dialogue access, try `elevenlabs_http` and a compatible model and voice. The optional `gemini` provider requires a compatible Gemini TTS model and a voice such as `Kore`. |
| Waiting and closing | `USER_SPEECH_TIMEOUT_SECS=1.0` after Silero detects silence. An unfinished phrase adds `CONTINUATION_GRACE_SECS=1.25`. The idle check uses `INTERVIEW_IDLE_SECS=12`. The target after screening is `INTERVIEW_TARGET_SECS=300`. |
| Drafts and findings | `INTERVIEW_PREFETCH=true` and `POST_CALL_EXTRACTION=true`. Set either to `false` to disable it. |
| Post-call fallback | `EXTRACTION_FALLBACK_MODEL=gemini-3.5-flash-lite`. Set to an empty value to disable the alternate after a rate limit or temporary service error. |
| English translations | `TRANSLATION_MODEL=gemini-3.5-flash-lite`, `TRANSLATION_FALLBACK_MODEL=gemini-3.1-flash-lite`. Fallback translations are marked uncertain. |
| Vertex AI on the host | With application-default credentials, leave `GOOGLE_API_KEY` blank and set `GOOGLE_CLOUD_PROJECT`. `GOOGLE_CLOUD_LOCATION` defaults to `global`. `LLM_GOOGLE_CLOUD_LOCATION` overrides it for the interviewer alone. The standard Docker run uses API keys. |

If you are reusing an older `.env`, explicit model and region settings override these defaults. To reproduce the sample, use the two API keys and the voice in [the example](../.env.example). Leave out Vertex settings and model overrides.

## Connection checks

Compose publishes the Pipecat client on the local machine at [localhost:7860](http://localhost:7860/client/). The page uses HTTP. WebRTC negotiates a separate audio connection. The Docker harness keeps both ends of that connection inside Docker.

- **Page won’t load.** Check `docker compose ps` and `docker compose logs agent`. Another process might already be using port 7860.
- **Stuck on Connecting.** Allow microphone access for localhost, reload the page and reconnect. Some browsers hide local network addresses until permission is granted. If your network blocks WebRTC, use the [prerecorded caller](#run).
- **Connected but silent.** Check the agent logs, provider permissions and voice ID. The health check verifies the HTTP client is ready. It can’t validate model access.

## Replacing a recording

All scenarios ship with the required audio. Only use `python harness.py prepare --scenario conversation` on the host to generate missing recordings. It uses the current ElevenLabs voice ID and incurs charges. Changing that ID can change the caller’s voice. The `--force` flag replaces existing recordings. Keep the original audio and metadata together for reproducible comparisons.
