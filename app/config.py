"""Settings for the local interview agent and replay harness."""

import os
from pathlib import Path
from typing import Literal

from dotenv import dotenv_values
from pydantic import BaseModel, ConfigDict, Field, SecretStr


class Config(BaseModel):
    model_config = ConfigDict(alias_generator=str.upper, populate_by_name=True, extra="ignore")

    elevenlabs_api_key: SecretStr = SecretStr("")
    sarvam_api_key: SecretStr = SecretStr("")
    google_api_key: SecretStr = SecretStr("")
    google_cloud_project: str = ""
    google_cloud_location: str = "global"
    stt_provider: Literal["elevenlabs", "gemini"] = "elevenlabs"
    stt_model: str = Field(default="scribe_v3_live", min_length=1)
    stt_language: str = "ln"
    stt_secondary_languages: str = "fr,en"
    stt_keyterms_profile: Literal["general", "interview"] = "interview"
    llm_model: str = Field(default="gemini-3.1-flash-lite", min_length=1)
    llm_google_cloud_location: str = ""
    interview_response_style: Literal["standard", "short"] = "short"
    # Keep the routine caption requests off the live interview model.
    translation_model: str = "gemini-3.5-flash-lite"
    translation_fallback_model: str = "gemini-3.1-flash-lite"
    extraction_fallback_model: str = "gemini-3.5-flash-lite"
    tts_provider: Literal["elevenlabs_dialogue", "elevenlabs_http", "gemini"] = "elevenlabs_dialogue"
    tts_model: str = Field(default="eleven_v4_turbo", min_length=1)
    tts_voice_id: str = ""
    user_speech_timeout_secs: float = Field(default=1.0, gt=0, allow_inf_nan=False)
    continuation_grace_secs: float = Field(default=1.25, ge=0, le=3, allow_inf_nan=False)
    interview_prefetch: bool = True
    post_call_extraction: bool = True
    interview_target_secs: float = Field(default=300, gt=0, allow_inf_nan=False)
    interview_idle_secs: float = Field(default=12, gt=0, allow_inf_nan=False)

    @property
    def extraction_model(self) -> str:
        # Structured findings always use the Google client.
        return "gemini-3.5-flash-lite" if self.llm_model == "gemma4" else self.llm_model

    @classmethod
    def from_env(cls) -> "Config":
        # Read this project's .env only. Exported variables take precedence.
        env_file = Path(__file__).resolve().parents[1] / ".env"
        return cls.model_validate({**dotenv_values(env_file), **os.environ})

    def validate_live(self) -> None:
        """Check local settings before the WebRTC runner advertises readiness."""
        providers = []
        if self.stt_provider == "elevenlabs" or self.tts_provider != "gemini":
            providers.append("elevenlabs")
        if not self.google_cloud_project.strip() or "gemini" in (self.stt_provider, self.tts_provider):
            providers.append("google")
        if self.llm_model == "gemma4":
            providers.append("sarvam")
        missing = [f"{p.upper()}_API_KEY" for p in providers
                   if not getattr(self, f"{p}_api_key").get_secret_value().strip()]
        if self.tts_provider != "gemini" and not self.tts_voice_id.strip():
            missing.append("TTS_VOICE_ID")
        if missing:
            raise ValueError(f"Missing {', '.join(missing)}. Set these in .env using .env.example.")

    def api_key(self, provider: Literal["elevenlabs", "google", "sarvam"]) -> str:
        key = getattr(self, f"{provider}_api_key").get_secret_value().strip()
        if not key:
            raise ValueError(f"Set {provider.upper()}_API_KEY in this project's .env")
        return key
