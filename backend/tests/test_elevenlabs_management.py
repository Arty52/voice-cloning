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
    client = ElevenLabsManagement(SimpleNamespace(elevenlabs_api_base_url="https://example.test/v1"), transport=httpx.MockTransport(lambda r: httpx.Response(404) if r.method == "GET" else httpx.Response(200, json={})))
    assert asyncio.run(client.get_voice("missing", "key")) is None
    with pytest.raises(ProviderError, match="confirm"):
        asyncio.run(client.delete_voice("missing", "key"))
