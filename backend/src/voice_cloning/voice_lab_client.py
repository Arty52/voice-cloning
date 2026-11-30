"""Backend-only native voice transport. Worker credentials never reach browsers."""
import asyncio
import base64
import hashlib
from pathlib import Path
import time
from uuid import uuid4

import httpx

from .config import Settings
from .models import VoiceSample
from .voice_recipes import AcousticSettings


class VoiceLabError(Exception):
    def __init__(self, detail: str, status_code=503):
        self.detail, self.status_code = detail, status_code
        super().__init__(detail)


class VoiceLabClient:
    def __init__(self, settings: Settings):
        self.settings = settings

    def _client(self):
        if not self.settings.voice_lab_worker_url:
            raise VoiceLabError("Start and configure the local voice worker for synthesis and acoustic processing.")
        path = (Path(self.settings.voice_lab_worker_token_path) if self.settings.voice_lab_worker_token_path
                else self.settings.storage_dir / "voice-lab-worker" / "token")
        try:
            token = path.read_text().strip()
            if len(token) < 32:
                raise ValueError()
        except (OSError, ValueError) as exc:
            raise VoiceLabError("The local voice engine token file is unavailable or invalid.") from exc
        return httpx.AsyncClient(base_url=self.settings.voice_lab_worker_url.rstrip("/"),
            headers={"Authorization": "Bearer " + token}, timeout=httpx.Timeout(30, connect=3), trust_env=False)

    async def capabilities(self):
        try:
            async with self._client() as client:
                response = await client.get("/v1/capabilities")
                response.raise_for_status()
                data = response.json()
                if data.get("protocolVersion") != 1 or data.get("engine") != "qwen-mlx":
                    raise ValueError()
                return data
        except (httpx.HTTPError, ValueError) as exc:
            raise VoiceLabError("The local voice engine is unavailable or incompatible. Check its status and token.") from exc

    async def synthesize(self, text: str, sources: list[VoiceSample], *, weight_b=0, revision: str, seed=42) -> bytes:
        body = {"text": text, "sources": [{"sha256": s.sha256, "audio": base64.b64encode(s.content).decode()} for s in sources],
                "weightB": weight_b, "modelRevision": revision, "seed": seed}
        return await self._run(body)

    async def process(self, audio: bytes, settings: AcousticSettings) -> bytes:
        if settings.bypass:
            return audio
        return await self._run({"operation": "process", "audio": {
            "sha256": hashlib.sha256(audio).hexdigest(), "audio": base64.b64encode(audio).decode()},
            "settings": settings.model_dump(by_alias=True)})

    async def _run(self, body: dict) -> bytes:
        job_id = uuid4().hex
        async with self._client() as client:
            try:
                response = await client.post("/v1/jobs", json=body, headers={"Idempotency-Key": job_id})
                if response.status_code in (401, 409, 422, 503):
                    message = {401: "Local voice engine authentication failed.",
                        409: "The local voice engine is busy. Wait for the current render or cancel it.",
                        422: "The local voice engine rejected the settings or source audio.",
                        503: ("Build the native acoustic processor before applying acoustic edits." if body.get("operation") == "process"
                              else "Prepare the local Qwen engine before rendering.")}[response.status_code]
                    raise VoiceLabError(message, response.status_code)
                response.raise_for_status()
                deadline = time.monotonic() + 600
                while True:
                    response = await client.get(f"/v1/jobs/{job_id}")
                    response.raise_for_status()
                    job = response.json()
                    if job["status"] == "success":
                        response = await client.get(f"/v1/jobs/{job_id}/audio")
                        response.raise_for_status()
                        return response.content
                    if job["status"] in ("error", "canceled", "interrupted"):
                        raise VoiceLabError("Local voice processing did not complete. Check source audio and retry.", 502)
                    if time.monotonic() >= deadline:
                        raise VoiceLabError("Local voice processing timed out.", 504)
                    await asyncio.sleep(.25)
            except (httpx.HTTPError, ValueError, KeyError) as exc:
                raise VoiceLabError("The local voice engine connection failed. Retry after checking its status.") from exc
            finally:
                # Also covers a lost POST response and API cancellation.
                try:
                    await asyncio.shield(client.delete(f"/v1/jobs/{job_id}", timeout=5))
                except (httpx.HTTPError, asyncio.CancelledError):
                    pass
