"""ElevenLabs remix transport and account-bound candidate promotion."""
from __future__ import annotations

import base64
from dataclasses import dataclass
from hashlib import sha256
import hmac
import math
import re
import time

import httpx

from .config import Settings
from .providers import ProviderError, ProviderKeyContext
from .voice_recipes import ProviderBinding


@dataclass(frozen=True)
class RemixCandidate:
    generated_voice_id: str
    audio: bytes
    content_type: str
    duration_seconds: float
    account_fingerprint: str
    expires_at: float


def account_fingerprint(context: ProviderKeyContext) -> str:
    return sha256(context.cache_namespace.encode()).hexdigest()


def verify_binding(binding: ProviderBinding, context: ProviderKeyContext):
    if not hmac.compare_digest(binding.account_fingerprint, account_fingerprint(context)):
        raise ProviderError("This voice belongs to a different ElevenLabs key or account. Use the key that saved it.", 409)


def _identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,255}", value):
        raise ProviderError("ElevenLabs returned an invalid voice identifier.", 502)
    return value


class ElevenLabsRemix:
    def __init__(self, settings: Settings, *, transport=None, clock=time.time):
        self.settings, self.transport, self.clock = settings, transport, clock

    async def _request(self, method, path, context: ProviderKeyContext, payload=None):
        try:
            async with httpx.AsyncClient(timeout=120, transport=self.transport) as client:
                response = await client.request(method, self.settings.elevenlabs_api_base_url + path,
                    headers={"xi-api-key": context.api_key}, json=payload)
                response.raise_for_status()
                data = response.json()
                if not isinstance(data, dict):
                    raise ValueError()
                return data
        except httpx.HTTPStatusError as exc:
            code = exc.response.status_code
            messages = {
                401: "ElevenLabs rejected this key or its voice generation permission.",
                403: "This ElevenLabs account cannot remix the selected voice.",
                404: "The provider voice or preview is unavailable. Generate fresh candidates.",
                409: "ElevenLabs could not use this voice or preview. Generate fresh candidates.",
                422: "ElevenLabs rejected the remix prompt, voice, or preview text.",
                429: "ElevenLabs quota or rate limit reached. Check usage before retrying.",
            }
            raise ProviderError(messages.get(code, "ElevenLabs remixing failed. Retry after checking provider status."),
                                code if code in messages else 502) from exc
        except httpx.RequestError as exc:
            raise ProviderError("Unable to reach ElevenLabs for this remix.", 503) from exc
        except ValueError as exc:
            raise ProviderError("ElevenLabs returned an invalid remix response.", 502) from exc

    async def check_eligibility(self, voice_id: str, context: ProviderKeyContext):
        data = await self._request("GET", f"/voices/{_identifier(voice_id)}", context)
        sharing = data.get("sharing") or {}
        owned = data.get("is_owner") is True and data.get("category") in {"cloned", "professional", "generated"}
        explicitly_allowed = isinstance(sharing, dict) and sharing.get("voice_mixing_allowed") is True
        if not owned and not explicitly_allowed:
            raise ProviderError("This provider voice is not eligible for remixing. Choose an owned clone or an allowed library voice.", 422)

    async def previews(self, voice_id: str, prompt: str, text: str, strength: float, context: ProviderKeyContext) -> tuple[RemixCandidate, ...]:
        prompt, text = prompt.strip(), text.strip()
        if not 5 <= len(prompt) <= 1000 or not 100 <= len(text) <= 1000 or not math.isfinite(strength) or not 0 <= strength <= 1:
            raise ProviderError("Use a 5–1000 character remix prompt, 100–1000 character preview, and strength from 0 to 1.", 422)
        await self.check_eligibility(voice_id, context)
        data = await self._request("POST", f"/text-to-voice/{_identifier(voice_id)}/remix", context,
            {"voice_description": prompt, "text": text, "prompt_strength": strength,
             "auto_generate_text": False, "stream_previews": False, "seed": 42})
        try:
            previews = data["previews"]
            if not isinstance(previews, list) or not 1 <= len(previews) <= 3:
                raise ValueError()
            candidates = []
            for item in previews:
                encoded = item["audio_base_64"]
                if not isinstance(encoded, str) or len(encoded) > 14 * 1024 * 1024:
                    raise ValueError()
                audio = base64.b64decode(encoded, validate=True)
                content_type = item["media_type"]
                duration = float(item["duration_secs"])
                if not audio or content_type not in {"audio/mpeg", "audio/mp3", "audio/wav"} or not math.isfinite(duration) or duration <= 0:
                    raise ValueError()
                candidates.append(RemixCandidate(_identifier(item["generated_voice_id"]), audio,
                    "audio/mpeg" if content_type == "audio/mp3" else content_type, duration,
                    account_fingerprint(context), self.clock() + 1800))
            return tuple(candidates)
        except (KeyError, ValueError, TypeError) as exc:
            raise ProviderError("ElevenLabs returned invalid remix preview audio.", 502) from exc

    def validate_promotion(self, candidate: RemixCandidate, name: str, context: ProviderKeyContext):
        if not hmac.compare_digest(candidate.account_fingerprint, account_fingerprint(context)):
            raise ProviderError("This candidate belongs to a different ElevenLabs key or account.", 409)
        if self.clock() >= candidate.expires_at:
            raise ProviderError("This remix preview expired. Generate fresh candidates.", 410)
        if not name.strip() or len(name.strip()) > 255:
            raise ProviderError("Use a voice name between 1 and 255 characters.", 422)
        _identifier(candidate.generated_voice_id)

    async def promote(self, candidate: RemixCandidate, name: str, prompt: str, context: ProviderKeyContext, *, management_marker: str | None = None) -> ProviderBinding:
        self.validate_promotion(candidate, name, context)
        data = await self._request("POST", "/text-to-voice", context, {
            "voice_name": name.strip(), "voice_description": management_marker or ("Voice Lab remix: " + prompt.strip())[:1000],
            "generated_voice_id": _identifier(candidate.generated_voice_id)})
        return ProviderBinding(voice_id=_identifier(data.get("voice_id")), account_fingerprint=candidate.account_fingerprint)
