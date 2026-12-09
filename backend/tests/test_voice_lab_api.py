import asyncio
from contextlib import asynccontextmanager
import time

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from voice_cloning.api.routes.voice_lab import create_voice_lab_router
from test_voice_lab_service import fixture


@pytest.fixture
def client(tmp_path):
    service, library, native, provider, a, b = fixture(tmp_path)
    @asynccontextmanager
    async def lifespan(app):
        yield
        await service.close()
    app = FastAPI(lifespan=lifespan)
    app.include_router(create_voice_lab_router(service))
    with TestClient(app) as c:
        yield c, service, library, a, b


def wait_job(client, job_id, headers=None):
    for _ in range(100):
        response = client.get(f"/api/voice-lab/previews/{job_id}", headers=headers)
        assert response.status_code == 200
        job = response.json()
        if job["status"] not in ("pending", "running"):
            return job
        time.sleep(.01)
    raise AssertionError("Preview did not complete")


def test_blend_route_journey_and_save_response(client):
    c, service, library, a, b = client
    assert c.get("/api/voice-lab/capabilities").json()["local"]["ready"]
    started = c.post("/api/voice-lab/previews", json={"mode": "blend", "sourceVoiceId": a.id,
        "secondVoiceId": b.id, "engine": "qwen-mlx", "weightB": .25, "text": "Hello"})
    assert started.status_code == 202
    job = wait_job(c, started.json()["id"])
    assert job["status"] == "success"
    candidate = job["candidates"][0]
    audio = c.get(candidate["audioUrl"])
    assert audio.content == b"rendered audio" and audio.headers["content-type"] == "audio/wav"
    request = {"name": "New Blend", "candidateId": candidate["id"], "expectedFingerprint": job["fingerprint"],
               "acoustics": {"pace": .9}}
    result = c.post(f"/api/voice-lab/previews/{job['id']}/save", json=request)
    assert result.status_code == 201
    assert result.json()["voice"]["voiceDefinition"]["acoustics"]["pace"] == .9
    assert c.delete(f"/api/voice-lab/previews/{job['id']}").status_code == 200
    assert c.get(candidate["audioUrl"]).status_code == 404
    assert library.get_asset("new-blend").voice_definition.engine == "qwen-mlx"


@pytest.mark.parametrize("change", [{"sourceVoiceId": "missing"}, {"mode": "blend"},
    {"mode": "remix", "engine": "qwen-mlx"}, {"text": ""}, {"arbitraryPath": "/etc/passwd"}])
def test_invalid_requests_have_no_side_effects(client, change):
    c, service, library, a, b = client
    response = c.post("/api/voice-lab/previews", json={"sourceVoiceId": a.id, "text": "Hello", **change})
    assert response.status_code in (404, 422)
    assert not service.store.jobs


def test_provider_preview_routes_require_original_key_and_hide_private_fields(client):
    c, service, _, a, _ = client
    headers = {"X-Voice-Provider-Key": "browser-secret"}
    started = c.post("/api/voice-lab/previews", json={"mode": "remix", "engine": "elevenlabs",
        "sourceVoiceId": a.id, "prompt": "More warmth", "text": "A useful audition sentence. " * 6}, headers=headers)
    job = wait_job(c, started.json()["id"], headers)
    assert job["status"] == "success"
    assert "generatedVoiceId" not in str(job) and "browser-secret" not in str(job)
    audio_url = job["candidates"][0]["audioUrl"]
    assert c.get(audio_url, headers={"X-Voice-Provider-Key": "other"}).status_code == 409
    assert c.get(audio_url, headers=headers).content == b"remix"


def test_save_reports_cloud_failure_separately(client):
    from voice_cloning.providers import ProviderError
    c, service, _, _, _ = client
    async def blocked(*args, **kwargs):
        raise ProviderError("Complete verification", 409, code="voice_verification_required")
    service.save = blocked
    response = c.post("/api/voice-lab/previews/preview/save", json={
        "name": "Voice", "candidateId": "c" * 32, "expectedFingerprint": "f" * 64})
    assert response.status_code == 409
    assert response.json() == {"detail": "Complete verification", "errorCode": "voice_verification_required"}
