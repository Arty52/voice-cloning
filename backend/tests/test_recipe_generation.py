import asyncio
import json
from dataclasses import asdict
from voice_cloning.persistence.jobs import _speech_job_from_payload

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from voice_cloning.api.routes.speech import create_speech_router
from voice_cloning.services.speech import generate_speech, SpeechServiceError
from voice_cloning.services.speech_jobs import SpeechJobService, SpeechJobSegmentInput
from voice_cloning.services.voice_lab_contracts import PreviewRequest
from test_voice_lab_service import fixture, complete, save_request


async def saved_voice(service, a, b):
    job = await complete(service, PreviewRequest(mode='blend', source_voice_id=a.id, second_voice_id=b.id, text='Preview'))
    return await service.save(job['id'], save_request(job, acoustics={'pitchSemitones': 2}))


async def disconnected():
    return False


def test_saved_local_voice_routes_without_a_provider_key_and_returns_snapshot(tmp_path):
    service, library, native, provider, a, b = fixture(tmp_path)
    saved = asyncio.run(saved_voice(service, a, b))
    provider.resolve_key = lambda *_: (_ for _ in ()).throw(AssertionError('Local voice must not resolve provider key'))
    app = FastAPI()
    renderer = service.renderer
    app.include_router(create_speech_router(renderer.settings, renderer.registry, renderer.cache, library, renderer))
    with TestClient(app) as client:
        result = client.post('/api/speech', data={'voiceId': saved.id, 'text': 'Fresh text', 'modelId': 'ignored-provider-model'})
    assert result.status_code == 200
    assert result.content == b'rendered audio shaped'
    assert result.headers['content-type'] == 'audio/wav'
    assert result.headers['x-provider-id'] == 'qwen-mlx'
    assert json.loads(result.headers['x-voice-definition']) == saved.voice_definition.payload()
    assert native.calls[-1][0] == 'Fresh text'
    assert provider.created_samples == []


@pytest.mark.parametrize('case', ['tuning', 'stale'])
def test_saved_voice_rejects_incompatible_tuning_and_stale_sources(tmp_path, case):
    async def run():
        service, library, native, provider, a, b = fixture(tmp_path)
        saved = await saved_voice(service, a, b)
        if case == 'stale':
            library.resolve_asset_path(a).write_bytes(b'changed')
        with pytest.raises(SpeechServiceError) as caught:
            await generate_speech(text='New text', voice_id=saved.id, model_id=None,
                voice_settings={'style': .5} if case == 'tuning' else None,
                settings=service.renderer.settings, provider=provider, voice_cache=service.renderer.cache,
                voice_library=library, recipe_renderer=service.renderer, is_disconnected=disconnected)
        assert caught.value.status_code == (422 if case == 'tuning' else 409)
    asyncio.run(run())


class JoinAudio:
    async def concatenate(self, paths, output_path, **kwargs):
        output_path.write_bytes(b''.join(path.read_bytes() for path in paths))


def test_mixed_dialogue_preserves_each_engine_and_recipe_on_reload(tmp_path):
    async def run():
        service, library, native, provider, a, b = fixture(tmp_path)
        saved = await saved_voice(service, a, b)
        jobs = SpeechJobService(service.renderer.settings, service.renderer.cache, library,
                                audio_processor=JoinAudio(), recipe_renderer=service.renderer)
        job = await jobs.create_job(text='Local. Provider.', default_voice_id=saved.id,
            segments=(SpeechJobSegmentInput(client_segment_id='local', text='Local. ', voice_id=saved.id, assignment_kind='default'),
                      SpeechJobSegmentInput(client_segment_id='provider', text='Provider.', voice_id=a.id, assignment_kind='assigned')),
            provider=provider, model_id=None, segment_gap_ms=0, voice_settings={'stability': .4}, provider_key='test-key')
        await jobs._tasks[job.id]
        result = jobs.get_job(job.id)
        assert result.status == 'success', result.error
        local, remote = result.segments
        assert local.voice_settings is None and remote.voice_settings == {'stability': .4}
        assert local.provider_id == 'qwen-mlx' and remote.provider_id == 'elevenlabs'
        assert local.voice_definition == saved.voice_definition.payload() and remote.voice_definition is None
        assert _speech_job_from_payload(json.loads(json.dumps(asdict(result)))).segments == result.segments
    asyncio.run(run())


def test_wav_segment_download_uses_matching_extension(tmp_path):
    from types import SimpleNamespace
    from voice_cloning.api.routes.speech_jobs import create_speech_jobs_router
    path = tmp_path / "segment.mp3"
    path.write_bytes(b"RIFFaudio")
    jobs = SimpleNamespace(segment_result_path=lambda *_: path, get_job=lambda _: SimpleNamespace(segments=[SimpleNamespace(id="segment", content_type="audio/wav")]))
    app = FastAPI()
    app.include_router(create_speech_jobs_router(None, jobs))
    with TestClient(app) as client:
        response = client.get("/api/speech/jobs/job/segments/segment/result")
    assert response.headers["content-type"] == "audio/wav"
    assert 'filename="segment.wav"' in response.headers["content-disposition"]


def test_job_submission_reports_changed_recipe_source_as_conflict(tmp_path):
    from voice_cloning.api.routes.speech_jobs import create_speech_jobs_router
    service, library, native, provider, a, b = fixture(tmp_path)
    saved = asyncio.run(saved_voice(service, a, b))
    library.resolve_asset_path(a).write_bytes(b'changed source')
    renderer = service.renderer
    jobs = SpeechJobService(renderer.settings, renderer.cache, library, recipe_renderer=renderer)
    app = FastAPI()
    app.include_router(create_speech_jobs_router(renderer.registry, jobs))
    with TestClient(app) as client:
        response = client.post('/api/speech/jobs', json={
            'text': 'Hello', 'defaultVoiceId': saved.id,
            'segments': [{'text': 'Hello', 'voiceId': saved.id, 'assignmentKind': 'default'}]})
    assert response.status_code == 409
    assert 'source changed' in response.json()['detail']
    assert not jobs._jobs and not jobs._tasks and not provider.created_samples


def test_rejected_recipe_regeneration_preserves_successful_segment(tmp_path):
    from voice_cloning.providers import ProviderError
    async def run():
        service, library, native, provider, a, b = fixture(tmp_path)
        saved = await saved_voice(service, a, b)
        renderer = service.renderer
        jobs = SpeechJobService(renderer.settings, renderer.cache, library,
                                audio_processor=JoinAudio(), recipe_renderer=renderer)
        job = await jobs.create_job(text='Hello', default_voice_id=saved.id, provider=provider,
            model_id=None, segment_gap_ms=0, voice_settings=None, provider_key=None,
            segments=(SpeechJobSegmentInput(text='Hello', voice_id=saved.id, assignment_kind='default'),))
        await jobs._tasks[job.id]
        before = jobs.get_job(job.id)
        assert before.status == 'success'
        segment = before.segments[0]
        audio = jobs.segment_result_path(job.id, segment.id).read_bytes()
        library.resolve_asset_path(a).write_bytes(b'changed source')
        with pytest.raises(ProviderError, match='source changed'):
            await jobs.regenerate_segment(job.id, segment.id, provider=provider, provider_key=None)
        assert jobs.get_job(job.id) == before
        assert not jobs._tasks
        assert jobs.segment_result_path(job.id, segment.id).read_bytes() == audio
    asyncio.run(run())
