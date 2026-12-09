import asyncio
from dataclasses import replace
from types import SimpleNamespace

import pytest

from test_cloud_voices import fixture
from voice_cloning.models import SpeechResult
from voice_cloning.services.speech_jobs import SpeechJobService, SpeechJobSegmentInput, SpeechJobServiceError


class Audio:
    async def concatenate(self, paths, output_path, **kwargs):
        output_path.write_bytes(b"|".join(p.read_bytes() for p in paths))


def setup(tmp_path, count=12, limit=10):
    c, p, library, assets = fixture(tmp_path, count, limit)
    generated = []
    async def speech(voice_id, text, *args, **kwargs):
        generated.append(text)
        return SpeechResult(text.encode(), len(text), None)
    p.create_speech = speech
    jobs = SpeechJobService(p.settings, c.cache, library, audio_processor=Audio(), recipe_renderer=SimpleNamespace(rotation=c))
    return c, p, library, assets, jobs, generated


async def start(jobs, provider, assets, order):
    texts = [f"Line {index} voice {voice}" for index, voice in enumerate(order)]
    job = await jobs.create_job(text="".join(texts), default_voice_id=assets[0].id, provider=provider, model_id=None,
        segment_gap_ms=0, voice_settings=None, provider_key=None,
        segments=tuple(SpeechJobSegmentInput(text=text, voice_id=assets[voice].id, assignment_kind="assigned") for text, voice in zip(texts, order)))
    await jobs._tasks[job.id]
    return jobs.get_job(job.id), texts


def test_grouped_twelve_voice_job_preserves_canonical_audio_order(tmp_path):
    async def run():
        c, p, library, assets, jobs, generated = setup(tmp_path)
        order = list(range(12)) * 2
        job, texts = await start(jobs, p, assets, order)
        assert job.status == "success", job.error
        assert generated[:2] == [texts[0], texts[12]]
        assert jobs.result_path(job.id).read_bytes() == "|".join(texts).encode()
        assert p.operations == 12
        assert len(p.remote) == 10
        c.close()
    asyncio.run(run())


def test_resume_keeps_completed_segments_and_rechecks_verification(tmp_path):
    async def run():
        c, p, library, assets, jobs, generated = setup(tmp_path, 3, 2)
        original_create = p.create_voice
        async def create(*args, **kwargs):
            p.verify = p.operations == 1
            return await original_create(*args, **kwargs)
        p.create_voice = create
        job, texts = await start(jobs, p, assets, [0, 1, 2, 0])
        assert job.status == "error"
        assert job.error_code == "voice_verification_required"
        assert len(generated) == 2
        successful = {s.id: jobs._segment_path(job.id, s.id).read_bytes() for s in job.segments if s.status == "success"}
        for key, remote in p.remote.items():
            p.remote[key] = replace(remote, requires_verification=False)
        await jobs.resume_job(job.id, provider=p, provider_key=None)
        first_task = jobs._tasks[job.id]
        await jobs.resume_job(job.id, provider=p, provider_key=None)
        assert jobs._tasks[job.id] is first_task
        await first_task
        result = jobs.get_job(job.id)
        assert result.status == "success", result.error
        assert len(generated) == len(texts)
        assert p.operations == 3
        assert jobs.result_path(job.id).read_bytes() == "|".join(texts).encode()
        assert all(jobs._segment_path(job.id, sid).read_bytes() == content for sid, content in successful.items())
        c.close()
    asyncio.run(run())


def test_resume_rejects_changed_audio_and_sources(tmp_path):
    async def run():
        c, p, library, assets, jobs, _ = setup(tmp_path, 2, 1)
        library.update_asset(assets[0].id, cloud_retention="never")
        job, _ = await start(jobs, p, assets, [0, 1])
        assert job.status == "error"
        first = job.segments[0]
        path = jobs._segment_path(job.id, first.id)
        original = path.read_bytes()
        path.write_bytes(b"changed")
        with pytest.raises(SpeechJobServiceError, match="Retained audio"):
            await jobs.resume_job(job.id, provider=p, provider_key=None)
        path.write_bytes(original)
        library.resolve_asset_path(assets[1]).write_bytes(b"changed source")
        with pytest.raises(SpeechJobServiceError, match="sources changed"):
            await jobs.resume_job(job.id, provider=p, provider_key=None)
        c.close()
    asyncio.run(run())


def test_resume_api_keeps_error_classification_and_accepts_provider_key(tmp_path):
    from test_api import make_client, wait_for_speech_job
    from voice_cloning.providers import ProviderError
    client, provider = make_client(tmp_path)
    provider.create_voice_error = ProviderError("Verify the voice.", 409, code="voice_verification_required")
    with client:
        response = client.post("/api/speech/jobs", json={"text": "Hello", "defaultVoiceId": "default", "segments": [{"text": "Hello", "voiceId": "default", "assignmentKind": "default"}]})
        assert response.status_code == 202
        job_id = response.json()["job"]["id"]
        failed = wait_for_speech_job(client, job_id, status="error")
        assert failed["errorCode"] == "voice_verification_required"
        assert failed["errorVoiceId"] == "default"
        provider.create_voice_error = None
        resumed = client.post(f"/api/speech/jobs/{job_id}/resume", headers={"X-Voice-Provider-Key": "browser-key"})
        assert resumed.status_code == 202
        assert wait_for_speech_job(client, job_id)["status"] == "success"
        assert provider.create_voice_api_keys[-1] == "browser-key"


def test_job_recovery_fields_survive_persistence_payload(tmp_path):
    import json
    from dataclasses import asdict
    from voice_cloning.persistence.jobs import _speech_job_from_payload
    async def run():
        c, p, library, assets, jobs, _ = setup(tmp_path, 2, 1)
        library.update_asset(assets[0].id, cloud_retention="never")
        job, _ = await start(jobs, p, assets, [0, 1])
        restored = _speech_job_from_payload(json.loads(json.dumps(asdict(job))))
        assert restored == job
        c.close()
    asyncio.run(run())


def test_shutdown_drains_active_generation_before_releasing_registry(tmp_path):
    async def run():
        c, p, _, assets, jobs, _ = setup(tmp_path, 1, 1)
        entered, release = asyncio.Event(), asyncio.Event()
        original = p.create_speech
        async def slow(*args, **kwargs):
            entered.set()
            await release.wait()
            return await original(*args, **kwargs)
        p.create_speech = slow
        job = await jobs.create_job(text="Hello", default_voice_id=assets[0].id, provider=p,
            model_id=None, segment_gap_ms=0, voice_settings=None, provider_key=None,
            segments=(SpeechJobSegmentInput(text="Hello", voice_id=assets[0].id, assignment_kind="assigned"),))
        await entered.wait()
        closing = asyncio.create_task(jobs.close())
        for _ in range(5):
            await asyncio.sleep(0)
        assert not closing.done() and c.active
        release.set()
        await closing
        assert not jobs._tasks and not c.active
        assert jobs.get_job(job.id).status == "canceled"
        c.close()
    asyncio.run(run())


def test_job_rechecks_source_after_waiting_for_account(tmp_path):
    async def run():
        c, p, library, assets, jobs, generated = setup(tmp_path, 1, 1)
        entered, release = asyncio.Event(), asyncio.Event()
        async def hold_account():
            async with c.operation(p):
                entered.set()
                await release.wait()
        holder = asyncio.create_task(hold_account())
        await entered.wait()
        job = await jobs.create_job(text="Hello", default_voice_id=assets[0].id, provider=p,
            model_id=None, segment_gap_ms=0, voice_settings=None, provider_key=None,
            segments=(SpeechJobSegmentInput(text="Hello", voice_id=assets[0].id, assignment_kind="assigned"),))
        task = jobs._tasks[job.id]
        for _ in range(5):
            await asyncio.sleep(0)
        assert jobs.get_job(job.id).phase == "waiting_for_account"
        library.resolve_asset_path(assets[0]).write_bytes(b"changed source while queued")
        release.set()
        await holder
        await task
        result = jobs.get_job(job.id)
        assert result.status == "error"
        assert result.error_code == "voice_source_changed"
        assert result.error_voice_id == assets[0].id
        assert not p.operations and not p.deleted and not generated
        c.close()
    asyncio.run(run())
