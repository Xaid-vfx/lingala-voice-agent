"""Synthetic prerecorded caller using the agent's existing local WebRTC endpoint."""

import argparse
import asyncio
from datetime import datetime, timezone
from fractions import Fraction
import hashlib
import json
import re
import unicodedata
from pathlib import Path
import time
import wave

import aiohttp
from aiortc import (
    AudioStreamTrack, RTCConfiguration, RTCIceServer, RTCPeerConnection, RTCSessionDescription,
)
from av import AudioFrame, AudioResampler
from loguru import logger
import numpy as np

from app.config import Config
from app.playback import AudioMonitor
from app.records import latency_summary

ROOT = Path(__file__).resolve().parent
RATE = 16000


def playback_cut_before_stop(signals, stop):
    """Match a single playback interruption rather than later idle cancellation signals."""
    if stop is None:
        return False
    while_playing = [stamp for stamp in signals if stamp <= stop]
    return len(while_playing) == 1 and stop - while_playing[0] <= 0.1


def script_difference(expected, actual):
    """Character mismatch versus intended script, not verified real-speech CER."""
    def normalize(text):
        return re.sub(r'[^\w]', '', ''.join(c for c in unicodedata.normalize('NFD', text.casefold())
                                          if not unicodedata.combining(c)))
    left, right = normalize(expected), normalize(actual)
    previous = list(range(len(right) + 1))
    for i, a in enumerate(left, 1):
        current = [i]
        for j, b in enumerate(right, 1):
            current.append(min(current[-1]+1, previous[j]+1, previous[j-1]+(a != b)))
        previous = current
    return round(previous[-1] / max(len(left), 1), 3)


def wav_writer(path):
    output = wave.open(str(path), "wb")
    output.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
    return output


def fixture_path(step):
    return ROOT / "fixtures" / "audio" / f"{step['id']}.wav"


def load_scenario(name):
    if name == "sample":
        return json.loads((ROOT / "fixtures" / "sample.json").read_text())
    scenario = json.loads((ROOT / "fixtures" / "conversation.json").read_text())
    if name == "turn-taking":
        suite = json.loads((ROOT / "fixtures" / "turn_taking.json").read_text())
        scenario["name"] = suite["name"]
        scenario["recordings"] = [*scenario["steps"], *suite["recordings"]]
        scenario["steps"] = [dict(step, **suite["step_overrides"].get(step["id"], {}))
                             for step in scenario["steps"]]
        scenario["opening_probes"] = suite["opening_probes"]
    elif name in {"code-switching", "interview-flow", "interview-meaning"}:
        suite = json.loads((ROOT / "fixtures" / f"{name.replace('-', '_')}.json").read_text())
        shared = []
        if name == "interview-meaning":
            shared = json.loads((ROOT / "fixtures" / "code_switching.json").read_text())["recordings"]
        fixtures = {step["id"]: step for step in [*scenario["steps"], *shared, *suite["recordings"]]}
        scenario["name"] = suite["name"]
        overrides = suite.get("step_overrides", {})
        scenario["steps"] = [dict(fixtures[key], **overrides.get(key, {})) for key in suite["step_order"]]
        scenario["probe_order"] = suite.get("probe_order", [])
        scenario["recordings"] = [fixtures[key] for key in dict.fromkeys(scenario["probe_order"] + suite["step_order"])]
    return scenario


def read_pcm(asset):
    with wave.open(str(fixture_path({"id": asset})), "rb") as source:
        if (source.getnchannels(), source.getsampwidth(), source.getframerate()) != (1, 2, RATE):
            raise ValueError("Fixtures must be mono, 16-bit, 16 kHz WAV files.")
        return source.readframes(source.getnframes())


def trim_silence(pcm):
    samples = np.frombuffer(pcm, dtype="<i2").astype(np.int32)
    voice = np.flatnonzero(np.abs(samples) > 240)
    if not len(voice):
        return pcm
    lead, end = voice[[0, -1]]
    return pcm[2 * max(0, lead - 240):2 * min(len(samples), end + 400)]


def silence(ms):
    return b"\0" * (2 * RATE * ms // 1000)


def make_clip(step):
    if "noise_ms" in step:
        samples = RATE * step["noise_ms"] // 1000
        rng = np.random.default_rng(421)
        envelope = np.sin(np.linspace(0, np.pi, samples)) ** 2
        return (rng.normal(0, 5500, samples) * envelope).clip(-32768, 32767).astype("<i2").tobytes()
    if "parts" in step:
        return b"".join(silence(part) if isinstance(part, int) else trim_silence(read_pcm(part))
                        for part in step["parts"])
    pcm = read_pcm(step.get("asset", step["id"]))
    if "mid_clip_gap_ms" in step:
        # Insert silence at a quiet point, preserving all speech samples. This
        # exercises a media gap, without claiming to simulate RTP packet loss.
        samples = np.frombuffer(pcm, dtype="<i2").astype(np.int32)
        candidates = range(len(samples) // 3, len(samples) * 2 // 3, 80)
        split = min(candidates, key=lambda i: np.max(np.abs(samples[i-80:i+80]))) * 2
        pcm = pcm[:split] + silence(step["mid_clip_gap_ms"]) + pcm[split:]
    return pcm


async def prepare(cfg, scenario, force):
    """Generate fixtures once; subsequent runs replay the same bytes without TTS calls."""
    voice = cfg.tts_voice_id.strip()
    if not voice:
        raise ValueError("Set an ElevenLabs TTS_VOICE_ID in .env to prepare caller recordings.")
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=90)) as session:
        for step in scenario.get("recordings", scenario["steps"]):
            path = fixture_path(step)
            path.parent.mkdir(parents=True, exist_ok=True)
            metadata = path.with_suffix(".json")
            source = {key: step[key] for key in ("text", "english", "language")}
            source.update(model=scenario["recording_model"], voice_id=voice,
                          provenance=scenario["provenance"])
            if path.exists() and metadata.exists() and not force:
                old = json.loads(metadata.read_text())
                if all(old.get(k) == v for k, v in source.items()):
                    print(f"Using saved recording: {step['id']}", flush=True)
                    continue
                raise ValueError(f"Source changed for {step['id']}; use prepare --force to regenerate.")
            print(f"Recording {step['id']}: {step['english']}", flush=True)
            request = {"text": step["text"], "model_id": scenario["recording_model"]}
            if step["language"] != "mixed":
                request["language_code"] = step["language"]
            async with session.post(
                f"https://api.elevenlabs.io/v1/text-to-speech/{voice}",
                params={"output_format": "pcm_16000"},
                headers={"xi-api-key": cfg.api_key("elevenlabs")},
                json=request,
            ) as response:
                if response.status != 200:
                    # Do not dump provider responses, which can contain account information.
                    raise RuntimeError(f"Caller recording failed: ElevenLabs HTTP {response.status}")
                pcm = await response.read()
            if not pcm or len(pcm) % 2:
                raise ValueError("Provider returned empty or malformed 16-bit audio.")
            with wav_writer(path) as output:
                output.writeframes(pcm)
            source.update(pcm_sha256=hashlib.sha256(pcm).hexdigest(), seconds=len(pcm) / (RATE * 2))
            metadata.write_text(json.dumps(source, ensure_ascii=False, indent=2) + "\n")


class PrerecordedCaller(AudioStreamTrack):
    """Send 20 ms PCM frames, including silence, with real-time RTP timestamps."""
    def __init__(self, output, monitor=None):
        super().__init__()
        self.output = output
        self.origin = None
        self.position = 0
        self.pending = b""
        self.finished = None
        self.monitor = monitor

    async def recv(self):
        if self.origin is None:
            self.origin = time.monotonic()
        await asyncio.sleep(max(0, self.origin + self.position / RATE - time.monotonic()))
        pcm, self.pending = self.pending[:640], self.pending[640:]
        pcm = pcm.ljust(640, b"\0")
        self.output.writeframesraw(pcm)
        if self.monitor:
            self.monitor.push("caller", pcm)
        frame = AudioFrame(format="s16", layout="mono", samples=320)
        frame.planes[0].update(pcm)
        frame.sample_rate, frame.pts, frame.time_base = RATE, self.position, Fraction(1, RATE)
        self.position += 320
        if not self.pending and self.finished is not None and not self.finished.done():
            self.finished.set_result(None)
        return frame

    async def say(self, pcm):
        self.pending = pcm
        self.finished = asyncio.get_running_loop().create_future()
        await self.finished


class CallHarness:
    def __init__(self, cfg, args, scenario, directory):
        self.cfg, self.args, self.scenario, self.directory = cfg, args, scenario, directory
        self.started = time.monotonic()
        self.events, self.steps, self.jobs = [], [], []
        self.seen_segments = set()
        self.text_index = 0
        self.speaking = False
        self.last_audio = -100.0
        self.audible_frames = []
        self.call_id = None
        self.server_providers = None
        self.interview_prefetch = None
        self.flow_enabled = False
        self.transition_events = []
        self.probes = []
        self.monitor = AudioMonitor(device=args.output_device, muted=args.mute)
        print(f"Audio output: {self.monitor.device_name}. Both caller and agent are monitored; "
              "no microphone is opened. Close browser calls before testing.", flush=True)
        self.caller_wav = wav_writer(directory / "caller.wav")
        self.agent_wav = wav_writer(directory / "agent.wav")
        self.caller = PrerecordedCaller(self.caller_wav, self.monitor)
        self.pc = RTCPeerConnection(RTCConfiguration(
            [RTCIceServer("stun:stun.l.google.com:19302")],
        ))
        self.pc.addTrack(self.caller)
        self.channel = self.pc.createDataChannel("chat")
        self.channel.on("open", self.ready)
        self.channel.on("message", self.message)
        self.pc.on("track", self.track)

    def stamp(self, kind, **data):
        item = {"seconds": round(time.monotonic() - self.started, 3), "type": kind, **data}
        self.events.append(item)
        return item["seconds"]

    def ready(self):
        self.channel.send(json.dumps({
            "label": "rtvi-ai", "type": "client-ready", "id": "local-audio-harness",
            "data": {"version": "2.5.0", "about": {
                "library": "prerecorded-caller", "library_version": "1", "platform": "local",
            }},
        }))

    def message(self, raw):
        if not isinstance(raw, str):
            return
        try:
            item = json.loads(raw)
        except json.JSONDecodeError:
            return
        kind, data = item.get("type"), item.get("data") or {}
        self.stamp(kind, data=data)
        if kind == "error" and data.get("fatal") is False:
            print("  Nonfatal agent error. Waiting within the current timeout.", flush=True)
        if kind == "server-message" and data.get("kind") == "stt-reconnected":
            self.stamp("stt-reconnected")
            print("  Speech recognition reconnected.", flush=True)
        if kind == "server-message" and data.get("kind") == "call-info":
            self.call_id = data["call_id"]
            self.server_providers = data.get("providers")
            self.interview_prefetch = data.get("interview_prefetch")
            self.flow_enabled = bool(data.get("flow"))
            print(f"\nCALL {self.call_id}: prerecorded harness call (separate from the browser).", flush=True)
        if kind == "server-message" and data.get("kind") == "flow-state":
            self.transition_events.append(data)
            print(f"  Flow → {data['to']} ({data['reason']})", flush=True)
        if kind == "signalling" and item.get("message", {}).get("type") == "peerLeft":
            self.stamp("server-peer-left")
        if kind == "server-message" and data.get("kind") == "english-gloss":
            self.stamp("english-gloss", **{key: data[key] for key in ("label", "original", "english", "uncertain")})
            if not self.args.no_gloss:
                print(f"\n  [{data['call_id']} | {data['label']}] {data['original']}"
                      f"\n  ENGLISH (machine): {data['english']}", flush=True)
        if kind in ("bot-started-speaking", "bot-stopped-speaking"):
            self.speaking = kind == "bot-started-speaking"
            print(f"  Agent audio {'started' if self.speaking else 'stopped'}", flush=True)
        # bot-output repeats each segment as playback progresses. Translate once
        # per segment, never per token, and never delay sending caller audio.
        if kind == "user-transcription" and data.get("final", True):
            self.show_text("STT heard", data.get("text", ""))
        if kind == "bot-output":
            segment = data.get("segment_id", data.get("text"))
            if segment not in self.seen_segments:
                self.seen_segments.add(segment)
                self.show_text("Agent text (may be interrupted)", data.get("text", ""))

    def show_text(self, label, text):
        if not text:
            return
        self.text_index += 1
        label = f"T{self.text_index} {label}"
        print(f"  {label}: {text}", flush=True)

    def track(self, track):
        if track.kind == "audio":
            self.jobs.append(asyncio.create_task(self.receive_audio(track)))

    async def receive_audio(self, track):
        resampler = AudioResampler(format="s16", layout="mono", rate=RATE)
        first = True
        while True:
            frame = await track.recv()
            if first:
                self.stamp("agent-recording-start", note="agent.wav begins here; caller.wav has its own RTP start")
                first = False
            for converted in resampler.resample(frame):
                samples = converted.to_ndarray().reshape(-1)
                self.agent_wav.writeframesraw(samples.astype("<i2").tobytes())
                self.monitor.push("agent", samples.astype("<i2").tobytes())
                if np.sqrt(np.mean(samples.astype(np.float64) ** 2)) > 300:
                    self.last_audio = time.monotonic() - self.started
                    self.audible_frames.append(self.last_audio)

    def after(self, marker, kind):
        return [e for e in self.events if e["seconds"] >= marker and e["type"] == kind]

    async def wait(self, condition, description):
        try:
            async with asyncio.timeout(self.args.timeout):
                while True:
                    if any(e["data"].get("fatal") is not False for e in self.after(0, "error")):
                        raise RuntimeError("Agent reported a fatal or unclassified error. See the agent log.")
                    if condition():
                        return
                    if self.pc.connectionState in ("failed", "closed"):
                        raise RuntimeError(f"WebRTC connection {self.pc.connectionState}")
                    await asyncio.sleep(0.02)
        except TimeoutError:
            raise TimeoutError(f"Timed out waiting for {description}; inspect the server terminal.") from None

    async def wait_for_transcript(self, step, pcm, measurement):
        """Repeat a lost synthetic answer once, only on a confirmed STT reconnect."""
        marker = measurement["caller_start_seconds"]
        end = measurement["caller_end_seconds"]

        def final():
            return any(e["data"].get("final") and e["data"].get("text", "").strip()
                       for e in self.after(marker, "user-transcription"))

        def reply():
            return self.after(marker, "bot-started-speaking")

        def ready():
            return final() or reply() or self.after(marker, "stt-reconnected")

        await self.wait(ready, "a final caller transcript")
        if not final() and not reply():
            # Allow a delayed commit from the old socket to arrive.
            await asyncio.sleep(1.25)
            await self.wait(ready, "speech recognition recovery")
        if final():
            return marker, end
        if reply() or self.speaking:
            raise RuntimeError("Agent spoke without a final caller transcript. Check the recording.")
        if (step.get("interrupt") or not self.transition_events
                or self.transition_events[-1]["to"] != "interview"):
            raise RuntimeError("Speech recognition reconnected during a protected turn. No clip repeated.")

        print(f"  No final text after reconnect. Repeating {step['id']} once.", flush=True)
        marker = self.stamp("fixture-start", id=step["id"], english=step["english"], retry=True)
        measurement["retry_start_seconds"] = marker
        await asyncio.wait_for(self.caller.say(pcm), timeout=self.args.timeout)
        end = self.stamp("fixture-end", id=step["id"], retry=True)
        measurement["retry_end_seconds"] = end
        await self.wait(ready, "the repeated caller transcript")
        if not final():
            raise RuntimeError("Repeated clip produced no final transcript. Stopping without advancing.")
        return marker, end

    async def run(self):
        await self.pc.setLocalDescription(await self.pc.createOffer())
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as session:
            async with session.post(self.args.url.rstrip("/") + "/api/offer", json={
                "sdp": self.pc.localDescription.sdp, "type": self.pc.localDescription.type,
            }) as response:
                response.raise_for_status()
                answer = await response.json()
        await self.pc.setRemoteDescription(RTCSessionDescription(sdp=answer["sdp"], type=answer["type"]))
        await self.wait(lambda: self.after(0, "bot-started-speaking"), "greeting")
        await self.wait(lambda: self.last_audio > 0, "non-silent received greeting audio")
        await self.run_opening_probes()
        await self.wait(lambda: not self.speaking, "greeting to finish")
        for index, step in enumerate(self.scenario["steps"]):
            if step.get("interrupt"):
                # The preceding step deliberately leaves the agent's reply playing.
                await self.wait(lambda: self.speaking, "agent speech for interruption")
                await asyncio.sleep(0.5)
                await self.wait(lambda: self.speaking and
                                time.monotonic() - self.started - self.last_audio < 0.3,
                                "received agent speech to overlap")
            else:
                await self.wait(lambda: not self.speaking, "agent to finish")
                await asyncio.sleep(0.4)
            print(f"\nCALLER [{step['id']}] {step['text']}\n  Intended English: {step['english']}"
                  f"\n  Review: {step['review']}", flush=True)
            pcm = make_clip(step)
            marker = self.stamp("fixture-start", id=step["id"], english=step["english"])
            measurement = {"id": step["id"], "caller_start_seconds": marker,
                           "requested_interruption": bool(step.get("interrupt")),
                           "agent_speaking_at_start": self.speaking,
                           "recent_agent_audio_at_start": marker - self.last_audio < 0.3,
                           "pcm_sha256": hashlib.sha256(pcm).hexdigest()}
            if not {"parts", "mid_clip_gap_ms"}.intersection(step):
                measurement["fixture_sha256"] = hashlib.sha256(fixture_path(step).read_bytes()).hexdigest()
            self.steps.append(measurement)
            await asyncio.wait_for(self.caller.say(pcm), timeout=self.args.timeout)
            end = self.stamp("fixture-end", id=step["id"])
            measurement["caller_end_seconds"] = end
            marker, end = await self.wait_for_transcript(step, pcm, measurement)
            measurement["agent_started_before_caller_end"] = any(
                e["seconds"] < end for e in self.after(marker, "bot-started-speaking")
            )
            if step.get("interrupt"):
                stops = self.after(marker, "bot-stopped-speaking")
                measurement["observed_stop_delay_ms"] = (
                    round((stops[0]["seconds"] - marker) * 1000) if stops else None
                )
                measurement["interpretation"] = "Stop event is an observation, not proof of successful barge-in. Review audio and corrected reply."
                print(f"  Interruption observation: agent speaking={measurement['agent_speaking_at_start']}, "
                      f"recent received audio={measurement['recent_agent_audio_at_start']}, "
                      f"stop event after clip start={measurement['observed_stop_delay_ms']} ms. "
                      "Confirm with audio and the next reply.", flush=True)
            reply_marker = end
            await self.wait(lambda: self.after(reply_marker, "bot-started-speaking"), "agent reply")
            reply = self.after(reply_marker, "bot-started-speaking")[0]["seconds"]
            signals = [e["seconds"] for e in self.after(marker, "bot-interrupted") if e["seconds"] < end]
            measurement["interrupt_signals"] = len(signals)
            measurement["caller_turns_before_reply"] = len(self.after(marker, "user-stopped-speaking"))
            measurement["premature_turn_end"] = any(e["seconds"] < end - 0.04
                                                     for e in self.after(marker, "user-stopped-speaking"))
            if self.scenario.get("opening_probes") and step.get("interrupt"):
                delay = measurement["observed_stop_delay_ms"]
                stop = stops[0]["seconds"] if stops else None
                # RTVI also emits cancellation signals for ordinary turns while
                # output is idle. A barge-in must precede a playback stop.
                matched_stop = playback_cut_before_stop(signals, stop)
                measurement["playback_stop_followed_interruption"] = matched_stop
                measurement["silent_interrupt_signals"] = sum(t > stop for t in signals) if stop is not None else 0
                grace_end = stop + 0.25 if stop is not None else end
                measurement["audible_old_reply_after_drain"] = any(grace_end <= t < end for t in self.audible_frames)
                measurement["regression_passed"] = (
                    measurement["agent_speaking_at_start"] and measurement["recent_agent_audio_at_start"]
                    and matched_stop and delay is not None and delay <= 1200
                    and grace_end < end and not measurement["audible_old_reply_after_drain"]
                    and not measurement["agent_started_before_caller_end"]
                )
            if step.get("expect_one_turn"):
                measurement["regression_passed"] = (measurement.get("regression_passed", True)
                                                     and measurement["caller_turns_before_reply"] == 1
                                                     and not measurement["premature_turn_end"]
                                                     and not measurement["agent_started_before_caller_end"])
            # Include recovery time even if the harness had to repeat the clip.
            original_end = measurement["caller_end_seconds"]
            measurement["caller_end_to_agent_start_ms"] = round((reply - original_end) * 1000)
            # A turn event travels independently of audio. Search from the
            # end of the clip so a late data-channel event cannot hide audio.
            audio_marker = end
            await self.wait(lambda: self.last_audio >= audio_marker, "received reply audio")
            first_heard = next(t for t in self.audible_frames if t >= audio_marker)
            measurement["caller_end_to_received_audio_ms"] = round((first_heard - original_end) * 1000)
            transcripts = [e.get("data", {}).get("text", "") for e in self.after(marker, "user-transcription")
                           if e.get("data", {}).get("final")]
            measurement["recognized_text"] = " ".join(transcripts)
            measurement["script_character_difference"] = script_difference(step["text"], measurement["recognized_text"])
            print(f"  Script/transcript character difference: {measurement['script_character_difference']:.1%}. "
                  "Diagnostic only: the synthetic pronunciation is unverified.", flush=True)
            print(f"  Caller audio end to agent start event: {measurement['caller_end_to_agent_start_ms']} ms "
                  "(client observed; not model TTFT)", flush=True)
            next_step = self.scenario["steps"][index + 1] if index + 1 < len(self.scenario["steps"]) else {}
            if next_step and self.transition_events:
                stage = self.transition_events[-1]
                if stage["to"] != "interview":
                    raise RuntimeError(f"Expected the interview after {step['id']}, "
                                       f"got {stage['to']} ({stage['reason']}). Check the transcript.")
            if not next_step and self.flow_enabled:
                await self.verify_server_close(reply)
                failures = [x["id"] for x in self.probes + self.steps if x.get("regression_passed") is False]
                if failures:
                    raise RuntimeError(f"Turn-taking regression failed: {', '.join(failures)}")
                return
            if not next_step.get("interrupt"):
                await self.wait(lambda: not self.speaking, "reply to finish")
        # Let the shared server translator finish the final response without
        # delaying any audio/turn. Stop after a bounded wait if glosses are missing.
        last_caller = self.after(0, "fixture-start")[-1]["seconds"]
        final_segments = {}
        for event in self.after(last_caller, "bot-output"):
            data = event.get("data", {})
            final_segments.setdefault(data.get("segment_id", data.get("text")), data.get("text", ""))
        normalize = lambda value: re.sub(r'\s+', '', value)
        final_text = normalize("".join(final_segments.values()))
        deadline = time.monotonic() + 24
        while time.monotonic() < deadline:
            if any(e["type"] == "english-gloss" and "AGENT" in e["label"]
                   and normalize(e["original"]) == final_text
                   for e in self.events if e["seconds"] > last_caller):
                break
            await asyncio.sleep(0.1)

    async def run_opening_probes(self):
        for probe in self.scenario.get("opening_probes", []):
            await self.wait(lambda: self.speaking and
                            time.monotonic() - self.started - self.last_audio < 0.25,
                            "ongoing greeting for the overlap probe")
            print(f"  Overlap probe: {probe['id']}", flush=True)
            marker = self.stamp("overlap-probe-start", id=probe["id"])
            await asyncio.wait_for(self.caller.say(make_clip(probe)), timeout=self.args.timeout)
            end = self.stamp("overlap-probe-end", id=probe["id"])
            await asyncio.sleep(0.6)
            interrupts = len(self.after(marker, "bot-interrupted"))
            starts = len(self.after(marker, "user-started-speaking"))
            continued = self.last_audio > end + 0.04
            result = {"id": probe["id"], "interrupts": interrupts, "caller_turn_starts": starts,
                      "agent_audio_continued": continued,
                      "regression_passed": interrupts == 0 and starts == 0 and continued}
            self.probes.append(result)
            print(f"  Overlap probe {'passed' if result['regression_passed'] else 'failed'}: {result}", flush=True)

    async def verify_server_close(self, reply_start):
        await self.wait(lambda: [e["to"] for e in self.transition_events] ==
                        ["consent", "eligibility", "interview", "closing"], "all four flow stages")
        if self.transition_events[-1]["reason"] != "caller_requested_stop":
            raise RuntimeError("The final recording did not trigger a caller-requested close.")
        await self.wait(lambda: self.last_audio >= reply_start, "received goodbye audio")
        await self.wait(lambda: self.channel.readyState == "closed" or self.pc.connectionState == "closed",
                        "the server to disconnect WebRTC after goodbye")
        self.stamp("verified-server-close", reason=self.transition_events[-1]["reason"],
                   client_connection_state=self.pc.connectionState, data_channel=self.channel.readyState)
        print("  Goodbye audio arrived and the server closed WebRTC.", flush=True)

    async def close(self, error):
        await self.pc.close()
        for job in self.jobs:
            job.cancel()
        await asyncio.gather(*self.jobs, return_exceptions=True)
        self.caller_wav.close()
        self.agent_wav.close()
        await asyncio.sleep(0.12)
        self.monitor.close()
        record = {"scenario": self.scenario, "transport": "local WebRTC, prerecorded microphone",
                  "call_id": self.call_id,
                  "interview_prefetch": self.interview_prefetch,
                  "interview_transitions": self.transition_events,
                  "overlap_probes": self.probes,
                  "playback": {"device": self.monitor.device_name,
                               "frames_played": self.monitor.frames_played,
                               "dropped_blocks": self.monitor.dropped_blocks,
                               "underflows": self.monitor.underflows},
                  "providers": self.server_providers or {"stt": self.cfg.stt_provider, "stt_model": self.cfg.stt_model,
                                "llm_model": self.cfg.llm_model, "tts": self.cfg.tts_provider,
                                "tts_model": self.cfg.tts_model,
                                "translation_model": self.cfg.translation_model,
                                "stt_language": self.cfg.stt_language,
                                "secondary_languages": self.cfg.stt_secondary_languages,
                                "stt_keyterms_profile": self.cfg.stt_keyterms_profile},
                  "result": "incomplete" if error else "script finished; human review required",
                  "error": error, "measurements": self.steps, "events": self.events,
                  "limits": ["Synthetic inputs and machine translations are not native-speaker validation.",
                             "Scripted answers may not match every question in an open-ended interview.",
                             "Client events do not measure pure STT/LLM/TTS latency or prove semantic correctness."]}
        record["latency_summary"] = {
            "measurement": "caller_clip_end_to_first_received_audio",
            **latency_summary(m["caller_end_to_received_audio_ms"] for m in self.steps
                              if "caller_end_to_received_audio_ms" in m),
        }
        print("Received audio timing", record["latency_summary"], flush=True)
        (self.directory / "report.json").write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n")
        write_review(self.directory, record)
        print(f"\nSaved review.md, report.json, caller.wav and agent.wav in {self.directory}", flush=True)


def write_review(directory, record):
    """Render already-computed glosses; this makes no extra model calls."""
    glosses = {e["original"]: e["english"] for e in record["events"] if e["type"] == "english-gloss"}
    stats = record["latency_summary"]
    lines = ["# Recorded call review", "", record["scenario"]["provenance"], "",
             f"Result: {record['result']}", "",
             "English below is machine-translated. Agent text may include words interrupted before playback.", "",
             f"Clip end to first received speech across {stats['count']} replies. "
             f"Median {stats['median_ms']} ms, p90 {stats['p90_ms']} ms, maximum {stats['max_ms']} ms.", "",
             "| Fixture | Agent start event (ms) | Received audio (ms) | Stop event after clip start (ms) |",
             "| --- | ---: | ---: | ---: |"]
    for step in record["measurements"]:
        lines.append(f"| {step['id']} | {step.get('caller_end_to_agent_start_ms', 'unavailable')} ms "
                     f"| {step.get('caller_end_to_received_audio_ms', 'unavailable')} "
                     f"| {step.get('observed_stop_delay_ms', 'not requested')} |")
    lines.extend(["", "Script differences below compare STT text to the intended script. They do not validate synthetic pronunciation.", ""])
    for step in record["measurements"]:
        if "script_character_difference" in step:
            lines.append(f"- {step['id']}: {step['script_character_difference']:.1%} character difference. Recognized: {step['recognized_text']}")
    lines.extend(["", "## Conversation", ""])
    for probe in record.get("overlap_probes", []):
        outcome = "passed" if probe["regression_passed"] else "failed"
        lines.append(f"- {probe['id']}: {outcome}. Interruption events: {probe['interrupts']}. "
                     f"Agent audio continued: {probe['agent_audio_continued']}.")
    for step in record["measurements"]:
        if "regression_passed" in step:
            outcome = "passed" if step["regression_passed"] else "failed"
            lines.append(f"- {step['id']}: {outcome}. Caller turn ends: {step['caller_turns_before_reply']}. "
                         f"Premature turn end: {step['premature_turn_end']}.")
    lines.append("")
    fixture_notes = {step["id"]: step.get("review") for step in record["scenario"]["steps"]}
    seen = set()
    for event in record["events"]:
        if event["type"] == "english-gloss":
            lines.extend([f"**{event['label']} (full utterance):** {event['original']}", "",
                          f"English (machine): {event['english']}", ""])
            continue
        if event["type"] == "fixture-start":
            lines.extend([f"### Caller recording: {event['id']}", "",
                          f"Intended English: {event['english']}", ""])
            if event.get("retry"):
                lines.extend(["Repeated after a speech recognition reconnect. Timing includes the outage.", ""])
            if fixture_notes.get(event["id"]):
                lines.extend([f"Review check: {fixture_notes[event['id']]}", ""])
            continue
        data = event.get("data", {})
        if event["type"] == "server-message" and data.get("kind") == "flow-state":
            lines.extend([f"**Flow → {data['to']}** ({data['reason']})", ""])
            continue
        if event["type"] == "verified-server-close":
            lines.extend(["**Hangup verified.** Goodbye audio arrived before the server closed the connection.", ""])
            continue
        if event["type"] == "user-transcription" and data.get("final"):
            label = "STT transcript"
        elif event["type"] == "bot-output":
            segment = data.get("segment_id", data.get("text"))
            if segment in seen:
                continue
            seen.add(segment)
            label = "Agent text"
        else:
            continue
        text = data.get("text", "")
        lines.extend([f"**{label} at {event['seconds']:.3f}s:** {text}", "",
                      f"English (machine): {glosses.get(text, '[See full-utterance translation]')}", ""])
    (directory / "review.md").write_text("\n".join(lines) + "\n")


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["prepare", "run"])
    parser.add_argument("--force", action="store_true", help="Regenerate saved caller fixtures (paid TTS).")
    parser.add_argument("--scenario", choices=["conversation", "sample", "turn-taking", "code-switching", "interview-flow",
                                               "interview-meaning"],
                        default="conversation")
    parser.add_argument("--url", default="http://127.0.0.1:7860")
    parser.add_argument("--timeout", type=float, default=45, help="Seconds to wait for each expected event.")
    parser.add_argument("--no-gloss", action="store_true", help="Hide shared server translations in this terminal.")
    parser.add_argument("--mute", action="store_true", help="Record audio without playing it aloud.")
    parser.add_argument("--output-device", type=int, help="PortAudio output ID (default: system output).")
    parser.add_argument("--list-devices", action="store_true", help="List audio outputs without starting a call.")
    args = parser.parse_args()
    if not 0 < args.timeout < 600:
        parser.error("--timeout must be greater than zero and less than 600 seconds")
    logger.remove()
    if args.list_devices:
        import sounddevice as sd
        print(sd.query_devices())
        return
    cfg = Config.from_env()
    scenario = load_scenario(args.scenario)
    print(scenario["provenance"], flush=True)
    if args.command == "prepare":
        await prepare(cfg, scenario, args.force)
        return
    for step in scenario.get("recordings", scenario["steps"]):
        if not fixture_path(step).exists():
            parser.error("Missing caller audio. First run: python harness.py prepare")
        metadata = fixture_path(step).with_suffix(".json")
        if metadata.exists():
            source = json.loads(metadata.read_text())
            if any(source.get(key) != step[key] for key in ("text", "english", "language")):
                parser.error(f"Recording source changed for {step['id']}; regenerate or update its provenance.")
    directory = ROOT / "outputs" / datetime.now(timezone.utc).strftime("harness-%Y%m%dT%H%M%S%fZ")
    directory.mkdir(parents=True)
    call = CallHarness(cfg, args, scenario, directory)
    error = None
    try:
        await call.run()
    except (Exception, asyncio.CancelledError) as exc:
        error = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        await call.close(error)


if __name__ == "__main__":
    asyncio.run(main())
