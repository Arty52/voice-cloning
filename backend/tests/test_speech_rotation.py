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
