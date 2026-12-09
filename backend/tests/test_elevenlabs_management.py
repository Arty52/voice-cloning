import asyncio
from types import SimpleNamespace

import httpx
import pytest

from voice_cloning.elevenlabs_management import ElevenLabsManagement, provider_failure
from voice_cloning.providers import ProviderError


def test_inventory_pagination_and_account_scope():
    requests = []
    def handle(request):
        requests.append(request)
        if request.url.path.endswith("/user"):
            return httpx.Response(200, json={"user_id": "user", "workspace_id": "workspace"})
        next_page = "next_page_token" in request.url.params
        return httpx.Response(200, json={"voices": [{"voice_id": "b" if next_page else "a", "is_owner": True, "category": "cloned"}], "has_more": not next_page, "next_page_token": None if next_page else "next"})
    client = ElevenLabsManagement(SimpleNamespace(elevenlabs_api_base_url="https://example.test/v1"), transport=httpx.MockTransport(handle))
    async def run():
        assert await client.account_id("key1") == await client.account_id("key2")
        assert [v.voice_id for v in await client.list_voices("key1")] == ["a", "b"]
    asyncio.run(run())
    assert requests[-1].url.path == "/v2/voices"


@pytest.mark.parametrize("status,code", [("voice_not_verified", "voice_verification_required"), ("voice_limit_reached", "voice_capacity_blocked"), ("voice_add_edit_limit_exceeded", "voice_operations_exhausted")])
def test_errors_are_distinct_and_do_not_echo_secrets(status, code):
    error = provider_failure(httpx.Response(400, json={"detail": {"status": status, "message": "secret-key"}}))
    assert error.code == code
    assert "secret" not in str(error)


def test_incomplete_inventory_fails_closed():
    client = ElevenLabsManagement(SimpleNamespace(elevenlabs_api_base_url="https://example.test/v1"), transport=httpx.MockTransport(lambda _: httpx.Response(200, json={"voices": [], "has_more": True})))
    with pytest.raises(ProviderError, match="pagination"):
        asyncio.run(client.list_voices("key"))


def test_get_missing_voice_and_delete_acknowledgment():
    client = ElevenLabsManagement(SimpleNamespace(elevenlabs_api_base_url="https://example.test/v1"), transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"voices": [], "has_more": False}) if r.method == "GET" else httpx.Response(200, json={})))
    assert asyncio.run(client.get_voice("missing", "key")) is None
    with pytest.raises(ProviderError, match="confirm"):
        asyncio.run(client.delete_voice("missing", "key"))


def test_subscription_preserves_unknown_limits():
    from voice_cloning.elevenlabs_client import _subscription_from_payload
    from voice_cloning.api.serializers import subscription_payload
    unknown = _subscription_from_payload({})
    assert unknown.voice_limit is None
    assert unknown.max_voice_add_edits is None
    summary = _subscription_from_payload({"voice_slots_used": 10, "voice_limit": 10, "voice_add_edit_counter": 60, "max_voice_add_edits": 65, "can_use_instant_voice_cloning": True})
    payload = subscription_payload(summary)
    assert payload["voiceSlotsUsed"] == payload["voiceLimit"] == 10
    assert payload["voiceAddEditCounter"] == 60
    assert payload["maxVoiceAddEdits"] == 65


@pytest.mark.parametrize("user_available", [True, False])
def test_subscription_reads_operation_maximum_from_user(monkeypatch, user_available):
    from voice_cloning.elevenlabs_client import ElevenLabsProvider
    calls = []
    def handle(request):
        calls.append(request.url.path)
        assert request.headers["xi-api-key"] == "test-key"
        if request.url.path.endswith("/subscription"):
            return httpx.Response(200, json={"voice_slots_used": 10, "voice_limit": 10, "voice_add_edit_counter": 60})
        return httpx.Response(200, json={"subscription": {"max_voice_add_edits": 65}, "email": "private@example.test"}) if user_available else httpx.Response(403)
    settings = SimpleNamespace(elevenlabs_api_base_url="https://example.test/v1", elevenlabs_api_key="test-key")
    management = ElevenLabsManagement(settings, transport=httpx.MockTransport(handle))
    monkeypatch.setattr(ElevenLabsProvider, "management", property(lambda _: management))
    summary = asyncio.run(ElevenLabsProvider(settings).get_subscription())
    assert summary.voice_slots_used == 10 and summary.voice_add_edit_counter == 60
    assert summary.max_voice_add_edits == (65 if user_available else None)
    assert calls == ["/v1/user/subscription", "/v1/user"]
    assert "private@" not in str(summary)


@pytest.mark.parametrize("status", [400, 413, 422])
def test_rejected_clone_upload_is_definitive(monkeypatch, status):
    from voice_cloning.elevenlabs_client import ElevenLabsProvider
    from voice_cloning.models import VoiceSample
    settings = SimpleNamespace(elevenlabs_api_base_url="https://example.test/v1", elevenlabs_api_key="test-key")
    transport = httpx.MockTransport(lambda _: httpx.Response(status, json={"detail": {"status": "invalid_sample", "message": "private-key"}}))
    client_type = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: client_type(transport=transport, **kwargs))
    with pytest.raises(ProviderError) as failure:
        asyncio.run(ElevenLabsProvider(settings).create_voice(VoiceSample(b"audio", "voice.wav", "audio/wav", "a" * 64)))
    assert failure.value.status_code == status
    assert failure.value.code == "provider_request_rejected"
    assert "private-key" not in str(failure.value)


def test_voice_lookup_uses_complete_inventory_for_ownership_and_absence():
    paths = []
    def handle(request):
        paths.append(request.url.path)
        assert request.url.path == "/v2/voices"
        if "next_page_token" not in request.url.params:
            return httpx.Response(200, json={"voices": [], "has_more": True, "next_page_token": "second"})
        return httpx.Response(200, json={"voices": [{"voice_id": "owned", "is_owner": True, "category": "cloned", "voice_verification": {"requires_verification": False}}], "has_more": False})
    client = ElevenLabsManagement(SimpleNamespace(elevenlabs_api_base_url="https://example.test/v1"), transport=httpx.MockTransport(handle))
    async def run():
        voice = await client.get_voice("owned", "key")
        assert voice.owned and voice.requires_verification is False
        assert await client.get_voice("deleted", "key") is None
    asyncio.run(run())
    assert paths == ["/v2/voices"] * 4


@pytest.mark.parametrize("status", [400, 403, 429, 503])
def test_voice_lookup_does_not_treat_failed_inventory_as_missing(status):
    client = ElevenLabsManagement(SimpleNamespace(elevenlabs_api_base_url="https://example.test/v1"), transport=httpx.MockTransport(lambda _: httpx.Response(status, json={})))
    with pytest.raises(ProviderError):
        asyncio.run(client.get_voice("voice", "key"))


def test_voice_lookup_requires_complete_inventory_even_after_a_match():
    response = {"voices": [{"voice_id": "voice", "is_owner": True}], "has_more": True}
    client = ElevenLabsManagement(SimpleNamespace(elevenlabs_api_base_url="https://example.test/v1"), transport=httpx.MockTransport(lambda _: httpx.Response(200, json=response)))
    with pytest.raises(ProviderError, match="pagination"):
        asyncio.run(client.get_voice("voice", "key"))
