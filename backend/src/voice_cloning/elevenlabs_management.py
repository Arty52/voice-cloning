"""ElevenLabs account-scoped voice management transport."""
from dataclasses import dataclass
from hashlib import sha256
from urllib.parse import quote

import httpx

from .providers import ProviderError


def provider_failure(response: httpx.Response) -> ProviderError:
    try:
        payload = response.json()
        detail = payload.get("detail", {}) if isinstance(payload, dict) else {}
        status = detail.get("status", "") if isinstance(detail, dict) else ""
    except ValueError:
        status = ""
    categories = {
        "voice_not_found": ("voice_not_found", "The cloud voice no longer exists.", 409),
        "voice_limit_reached": ("voice_capacity_blocked", "ElevenLabs voice slots are full.", 409),
        "max_voice_limit_reached": ("voice_capacity_blocked", "ElevenLabs voice slots are full.", 409),
        "voice_add_edit_limit_reached": ("voice_operations_exhausted", "ElevenLabs voice-operation allowance is exhausted.", 409),
        "voice_add_edit_limit_exceeded": ("voice_operations_exhausted", "ElevenLabs voice-operation allowance is exhausted.", 409),
        "voice_requires_verification": ("voice_verification_required", "Complete this voice's verification in ElevenLabs, then resume.", 409),
        "voice_not_verified": ("voice_verification_required", "Complete this voice's verification in ElevenLabs, then resume.", 409),
    }
    code, message, http_status = categories.get(status, ("provider_error", "ElevenLabs could not complete the request.", 502))
    if code == "provider_error" and response.status_code in {401, 403}:
        code, message, http_status = "provider_permission", "The ElevenLabs key lacks access to this operation.", 403
    elif code == "provider_error" and 400 <= response.status_code < 500 and response.status_code not in {408, 429}:
        code, message, http_status = "provider_request_rejected", "ElevenLabs rejected the request. Check the voice sample or request settings.", response.status_code
    elif code == "provider_error" and response.status_code == 429:
        code, message, http_status = "provider_rate_limit", "ElevenLabs rate limit reached. Retry later.", 429
    return ProviderError(message, http_status, code=code)


@dataclass(frozen=True)
class RemoteVoice:
    voice_id: str
    name: str
    description: str
    owned: bool
    category: str
    requires_verification: bool | None
    shared: bool

    @classmethod
    def parse(cls, payload):
        if not isinstance(payload, dict) or not isinstance(payload.get("voice_id"), str) or not payload["voice_id"]:
            raise ProviderError("ElevenLabs returned invalid voice metadata.")
        verification = payload.get("voice_verification") or {}
        required = verification.get("requires_verification")
        if verification.get("is_verified") is True:
            required = False
        if payload.get("safety_control") in {"CAPTCHA", "BAN", "ENTERPRISE_CAPTCHA", "ENTERPRISE_BAN"}:
            required = True
        return cls(payload["voice_id"], str(payload.get("name") or ""), str(payload.get("description") or ""),
                   payload.get("is_owner") is True, str(payload.get("category") or ""),
                   required if isinstance(required, bool) else None,
                   (payload.get("sharing") or {}).get("status") == "enabled")


class ElevenLabsManagement:
    def __init__(self, settings, *, transport=None):
        self.settings, self.transport = settings, transport

    async def request(self, method, path, key, *, version=1):
        base = self.settings.elevenlabs_api_base_url.rstrip("/")
        if version == 2:
            base = base.removesuffix("/v1") + "/v2"
        try:
            async with httpx.AsyncClient(timeout=30, transport=self.transport) as client:
                response = await client.request(method, base + path, headers={"xi-api-key": key})
            if response.status_code == 404 and method == "GET" and path.startswith("/voices/"):
                return None
            if response.is_error:
                raise provider_failure(response)
            result = response.json()
            if not isinstance(result, dict):
                raise ValueError()
            return result
        except httpx.RequestError as exc:
            raise ProviderError("Unable to reach ElevenLabs.", 503, code="provider_unavailable") from exc
        except (ValueError, TypeError) as exc:
            raise ProviderError("ElevenLabs returned invalid management data.", 502) from exc

    async def account_id(self, key):
        data = await self.request("GET", "/user", key)
        workspace, user = data.get("workspace_id"), data.get("user_id")
        identity = "workspace:" + workspace if isinstance(workspace, str) and workspace else "user:" + user if isinstance(user, str) and user else None
        if identity is None:
            raise ProviderError("Unable to confirm the ElevenLabs account. Rotation is paused.", 503, code="voice_metadata_unavailable")
        return sha256(identity.encode()).hexdigest()

    async def get_voice(self, voice_id, key):
        # The single-voice endpoint omits ownership and can return HTTP 400
        # for a deleted voice. The complete v2 inventory supplies ownership
        # and proves absence without interpreting unrelated request failures.
        return next((voice for voice in await self.list_voices(key) if voice.voice_id == voice_id), None)

    async def list_voices(self, key):
        voices, token, seen = [], None, set()
        while True:
            path = "/voices?page_size=100" + ("&next_page_token=" + quote(token, safe="") if token else "")
            data = await self.request("GET", path, key, version=2)
            if not isinstance(data.get("voices"), list):
                raise ProviderError("ElevenLabs returned invalid voice inventory.")
            voices.extend(RemoteVoice.parse(item) for item in data["voices"])
            if data.get("has_more") is False:
                return voices
            token = data.get("next_page_token")
            if data.get("has_more") is not True or not isinstance(token, str) or not token or token in seen:
                raise ProviderError("ElevenLabs voice inventory pagination is incomplete.")
            seen.add(token)

    async def delete_voice(self, voice_id, key):
        data = await self.request("DELETE", "/voices/" + quote(voice_id, safe=""), key)
        if data.get("status") != "ok":
            raise ProviderError("ElevenLabs did not confirm voice deletion.", 502, code="voice_mutation_uncertain")
