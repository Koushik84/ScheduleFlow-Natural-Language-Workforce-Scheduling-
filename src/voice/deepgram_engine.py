"""Layer 1 Multimodal Voice Engine: Deepgram Nova-3 STT & Deepgram Aura TTS."""

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict

ENV_PATH = Path(__file__).resolve().parents[2] / ".env"


class DeepgramVoiceEngine:
    """Calls Deepgram REST APIs (Aura TTS & Nova-3 STT) with zero external SDK dependency."""

    def __init__(self) -> None:
        self.api_key = os.environ.get("DEEPGRAM_API_KEY", "").strip()
        self._load_key_from_env()

    def _load_key_from_env(self) -> None:
        if not ENV_PATH.exists():
            return
        for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k, v = k.strip(), v.strip().strip('"').strip("'")
            if k == "DEEPGRAM_API_KEY" and v and not v.startswith("optional_"):
                self.api_key = v

    @property
    def configured(self) -> bool:
        self._load_key_from_env()
        return bool(self.api_key)

    def synthesize_speech(self, text: str, model: str = "aura-asteria-en") -> bytes:
        """Convert ScheduleFlow dialog text to natural MP3 audio via Deepgram Aura TTS."""
        if not self.configured:
            raise RuntimeError("DEEPGRAM_API_KEY not configured in .env")
        qs = urllib.parse.urlencode({"model": model})
        url = f"https://api.deepgram.com/v1/speak?{qs}"
        payload = json.dumps({"text": text}).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=payload,
            headers={
                "Authorization": f"Token {self.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.read()

    def transcribe_audio(
        self,
        audio_bytes: bytes,
        mime_type: str = "audio/webm",
        model: str = "nova-3",
    ) -> Dict[str, Any]:
        """Transcribe recorded audio bytes using Deepgram Nova-3 STT."""
        if not self.configured:
            raise RuntimeError("DEEPGRAM_API_KEY not configured in .env")
        qs = urllib.parse.urlencode(
            {"model": model, "smart_format": "true", "punctuate": "true"}
        )
        url = f"https://api.deepgram.com/v1/listen?{qs}"
        req = urllib.request.Request(
            url,
            data=audio_bytes,
            headers={
                "Authorization": f"Token {self.api_key}",
                "Content-Type": mime_type or "audio/webm",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=25) as resp:
            data = json.loads(resp.read().decode("utf-8"))

        alt = (
            data.get("results", {})
            .get("channels", [{}])[0]
            .get("alternatives", [{}])[0]
        )
        return {
            "transcript": (alt.get("transcript") or "").strip(),
            "confidence": float(alt.get("confidence") or 0.0),
            "model": model,
            "provider": "deepgram",
        }
