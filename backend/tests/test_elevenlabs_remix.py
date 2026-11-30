import asyncio
import base64
from dataclasses import replace
import json

import httpx
import pytest

from voice_cloning.elevenlabs_remix import ElevenLabsRemix, account_fingerprint, verify_binding
from voice_cloning.providers import ProviderError, resolve_elevenlabs_key
from test_persistence import make_settings


def adapter(tmp_path, handler, clock=lambda: 100):
    settings = make_settings(tmp_path)
    context = resolve_elevenlabs_key(settings, "test-browser-key")
    return ElevenLabsRemix(settings, transport=httpx.MockTransport(handler), clock=clock), context


def preview():
    return {"generated_voice_id": "preview-id", "audio_base_64": base64.b64encode(b"preview").decode(),
            "media_type": "audio/mpeg", "duration_secs": 4}


def test_remix_protocol_and_promotion_are_account_bound(tmp_path):
    requests = []
    def handler(request):
        requests.append(request)
        assert request.headers["xi-api-key"] == "test-browser-key"
        if request.method == "GET":
            return httpx.Response(200, json={"is_owner": True, "category": "cloned"})
        if request.url.path.endswith("/remix"):
            return httpx.Response(200, json={"previews": [preview()]})
        return httpx.Response(200, json={"voice_id": "saved-voice"})
    api, context = adapter(tmp_path, handler)
    candidates = asyncio.run(api.previews("source", "More warmth", "A preview sentence. " * 8, .5, context))
    assert candidates[0].audio == b"preview" and candidates[0].expires_at == 1900
    binding = asyncio.run(api.promote(candidates[0], "Warm Voice", "More warmth", context))
    verify_binding(binding, context)
    assert binding.account_fingerprint == account_fingerprint(context)
    assert "test-browser-key" not in binding.model_dump_json()
    assert requests[-1].url.path == "/v1/text-to-voice"
    assert json.loads(requests[-1].content)["generated_voice_id"] == "preview-id"
    other = replace(context, fingerprint="different-account")
    with pytest.raises(ProviderError, match="different"):
        asyncio.run(api.promote(candidates[0], "Warm", "More warmth", other))
    with pytest.raises(ProviderError, match="different"):
        verify_binding(binding, other)
    with pytest.raises(ProviderError, match="expired"):
        asyncio.run(api.promote(replace(candidates[0], expires_at=99), "Warm", "More warmth", context))
    assert len(requests) == 3


@pytest.mark.parametrize("metadata", [{}, {"category": "premade", "is_owner": False},
                                       {"category": "professional", "sharing": {"notice_period": 30}}])
def test_ineligible_voices_make_no_paid_request(tmp_path, metadata):
    requests = []
    def handler(request):
        requests.append(request)
        return httpx.Response(200, json=metadata)
    api, context = adapter(tmp_path, handler)
    with pytest.raises(ProviderError, match="not eligible"):
        asyncio.run(api.previews("source", "More warmth", "Preview text. " * 10, .5, context))
    assert len(requests) == 1 and requests[0].method == "GET"


@pytest.mark.parametrize("status", [401, 403, 404, 409, 422, 429, 500])
def test_provider_failures_are_sanitized(tmp_path, status):
    api, context = adapter(tmp_path, lambda _: httpx.Response(status, json={"detail": "private-key-and-path"}))
    with pytest.raises(ProviderError) as error:
        asyncio.run(api.previews("source", "More warmth", "Preview text. " * 10, .5, context))
    assert "private" not in str(error.value)


@pytest.mark.parametrize("invalid", [{"audio_base_64": "!bad!"}, {"duration_secs": "nan"}, {"media_type": "text/html"}, {"generated_voice_id": "../../path"}])
def test_invalid_preview_payloads_are_rejected(tmp_path, invalid):
    def handler(request):
        return httpx.Response(200, json={"is_owner": True, "category": "generated"} if request.method == "GET" else {"previews": [{**preview(), **invalid}]})
    api, context = adapter(tmp_path, handler)
    with pytest.raises(ProviderError):
        asyncio.run(api.previews("source", "More warmth", "Preview text. " * 10, .5, context))
