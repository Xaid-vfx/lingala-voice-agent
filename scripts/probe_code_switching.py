"""Compare Scribe settings on identical saved WAVs without requesting TTS."""

import argparse
import asyncio
import base64
from datetime import datetime, timezone
import json
from urllib.parse import urlencode

from websockets.asyncio.client import connect
from pipecat.services.elevenlabs.stt import language_to_elevenlabs_language
from pipecat.transcriptions.language import Language

from app.config import Config
from app.services import recognition_keyterms
from harness import ROOT, load_scenario, read_pcm, script_difference

PROFILES = {
    "baseline": ("ln", "fr,en", "general"),
    "lingala_french": ("ln", "fr", "general"),
    "auto_bilingual": ("auto", "lin,fr", "general"),
    "interview_terms": ("ln", "fr,en", "interview"),
}


async def recognize(cfg, pcm):
    query = [("model_id", cfg.stt_model), ("audio_format", "pcm_16000"),
             ("commit_strategy", "manual"), ("include_language_detection", "true")]
    if cfg.stt_language != "auto":
        query.append(("language_code", language_to_elevenlabs_language(Language(cfg.stt_language))))
    query.extend(("secondary_languages", lang) for lang in cfg.stt_secondary_languages.split(",") if lang)
    query.extend(("keyterms", term) for term in recognition_keyterms(cfg))
    url = "wss://api.elevenlabs.io/v1/speech-to-text/realtime?" + urlencode(query)
    headers = {"xi-api-key": cfg.api_key("elevenlabs")}
    async with asyncio.timeout(20):
        async with connect(url, additional_headers=headers) as socket:
            first = json.loads(await socket.recv())
            if first.get("message_type") != "session_started":
                raise RuntimeError(f"STT session did not start ({first.get('message_type')})")

            async def send():
                for offset in range(0, len(pcm), 2560):
                    chunk = pcm[offset:offset+2560]
                    await socket.send(json.dumps({"message_type": "input_audio_chunk",
                                                  "audio_base_64": base64.b64encode(chunk).decode(),
                                                  "sample_rate": 16000, "commit": False}))
                    await asyncio.sleep(len(chunk) / 32000)
                await socket.send(json.dumps({"message_type": "input_audio_chunk",
                                              "audio_base_64": "", "sample_rate": 16000, "commit": True}))

            sender = asyncio.create_task(send())
            try:
                async for message in socket:
                    response = json.loads(message)
                    kind = response.get("message_type")
                    if kind == "committed_transcript_with_timestamps":
                        await sender
                        return response.get("text", ""), response.get("language_code")
                    if kind not in {"partial_transcript", "committed_transcript"}:
                        raise RuntimeError(f"STT message type {kind}")
            finally:
                sender.cancel()
                await asyncio.gather(sender, return_exceptions=True)
    raise RuntimeError("Provider closed before returning a committed transcript")


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profiles", nargs="+", choices=sorted(PROFILES))
    args = parser.parse_args()
    cfg = Config.from_env()
    scenario = load_scenario("code-switching")
    fixtures = {entry["id"]: entry for entry in scenario["recordings"]}
    report = ROOT / "outputs" / datetime.now(timezone.utc).strftime("stt-profiles-%Y%m%dT%H%M%SZ.json")
    rows = []
    try:
        for name in args.profiles:
            primary, secondary, terms = PROFILES[name]
            profile = cfg.model_copy(update={"stt_language": primary, "stt_secondary_languages": secondary,
                                             "stt_keyterms_profile": terms})
            for fixture in scenario["probe_order"]:
                source = fixtures[fixture]
                actual, guess = await recognize(profile, read_pcm(fixture))
                row = {"profile": name, "fixture": fixture, "script": source["text"],
                       "intended_english": source["english"], "transcript": actual,
                       "language_guess": guess, "script_difference": script_difference(source["text"], actual)}
                rows.append(row)
                print(f"{name} | {fixture} | {guess or 'unknown'} | {actual}", flush=True)
    finally:
        report.parent.mkdir(exist_ok=True)
        report.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"Saved {report}", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
