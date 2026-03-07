from __future__ import annotations

import json
import mimetypes
import uuid
from pathlib import Path
from urllib import request

from ..config import Settings


class VoiceTranscriptionService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def is_enabled(self) -> bool:
        return self.settings.voice_feature_enabled and bool(self.settings.openai_api_key)

    def transcribe(self, audio_path: Path) -> str:
        if not self.is_enabled():
            raise RuntimeError("Voice transcription is disabled")
        if not audio_path.exists():
            raise FileNotFoundError(audio_path)
        boundary = f"jarvis-{uuid.uuid4().hex}"
        body = self._multipart_body(boundary, audio_path)
        req = request.Request(
            "https://api.openai.com/v1/audio/transcriptions",
            data=body,
            method="POST",
            headers={
                "Authorization": f"Bearer {self.settings.openai_api_key}",
                "Content-Type": f"multipart/form-data; boundary={boundary}",
            },
        )
        with request.urlopen(req, timeout=self.settings.llm_timeout_seconds) as response:
            payload = json.loads(response.read().decode("utf-8"))
        text = str(payload.get("text", "")).strip()
        if not text:
            raise RuntimeError("Transcription API returned empty text")
        return text

    def _multipart_body(self, boundary: str, audio_path: Path) -> bytes:
        mime = mimetypes.guess_type(audio_path.name)[0] or "audio/ogg"
        file_bytes = audio_path.read_bytes()
        chunks = [
            f"--{boundary}\r\n".encode(),
            b'Content-Disposition: form-data; name="model"\r\n\r\n',
            self.settings.transcription_model.encode(),
            b"\r\n",
            f"--{boundary}\r\n".encode(),
            f'Content-Disposition: form-data; name="file"; filename="{audio_path.name}"\r\n'.encode(),
            f"Content-Type: {mime}\r\n\r\n".encode(),
            file_bytes,
            b"\r\n",
            f"--{boundary}--\r\n".encode(),
        ]
        return b"".join(chunks)
