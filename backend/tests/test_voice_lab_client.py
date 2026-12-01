import asyncio
from dataclasses import replace

import httpx
import pytest

from voice_cloning.voice_lab_client import VoiceLabClient, VoiceLabError
from test_persistence import make_settings
from test_voice_recipes import sample


def transport_client(tmp_path, handler):
    settings = replace(make_settings(tmp_path), voice_lab_worker_url="http://worker.test")
    client = VoiceLabClient(settings)
    client._client = lambda: httpx.AsyncClient(base_url="http://worker.test", transport=httpx.MockTransport(handler))
    return client


def test_native_client_collects_and_deletes_job(tmp_path):
    requests = []
    def handler(request):
        requests.append(request)
        if request.url.path.endswith("/audio"):
            return httpx.Response(200, content=b"rendered")
        return httpx.Response(200, json={"status": "success"})
    client = transport_client(tmp_path, handler)
    result = asyncio.run(client.synthesize("Hello", [sample()], revision="revision"))
    assert result == b"rendered"
    assert requests[0].method == "POST" and requests[-1].method == "DELETE"
    assert requests[0].headers["Idempotency-Key"] in requests[-1].url.path


def test_native_client_cancellation_deletes_remote_job(tmp_path):
    methods = []
    async def handler(request):
        methods.append(request.method)
        if request.method == "GET":
            raise asyncio.CancelledError()
        return httpx.Response(200, json={"status": "running"})
    client = transport_client(tmp_path, handler)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(client.synthesize("Hello", [sample()], revision="revision"))
    assert methods == ["POST", "GET", "DELETE"]


@pytest.mark.parametrize("status", [401, 409, 422, 503])
def test_native_client_sanitizes_remote_errors(tmp_path, status):
    client = transport_client(tmp_path, lambda _: httpx.Response(status, text="private-token /private/path"))
    with pytest.raises(VoiceLabError) as error:
        asyncio.run(client.synthesize("Hello", [sample()], revision="revision"))
    assert "private" not in error.value.detail
    assert error.value.status_code == status


def test_native_client_configuration_and_capability_fail_closed(tmp_path):
    with pytest.raises(VoiceLabError, match="Start and configure"):
        asyncio.run(VoiceLabClient(make_settings(tmp_path)).capabilities())
    client = transport_client(tmp_path, lambda _: httpx.Response(200, json={"protocolVersion": 2}))
    with pytest.raises(VoiceLabError, match="incompatible"):
        asyncio.run(client.capabilities())
