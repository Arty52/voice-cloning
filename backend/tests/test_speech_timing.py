from dataclasses import asdict

import pytest
from pydantic import ValidationError

from voice_cloning.api.schemas import SpeechJobSegmentRequest
from voice_cloning.api.serializers import speech_job_segment_payload
from voice_cloning.models import SpeechJobSegment
from voice_cloning.persistence.jobs import _speech_segment_from_payload
from voice_cloning.services.speech_timing import validate_cue_windows


def test_timing_is_optional_and_allows_leading_silence_and_adjacent_cues():
    assert not validate_cue_windows([(None, None), (None, None)])
    assert validate_cue_windows([(2800, 8000), (8000, 10000), (12000, 13000)])


@pytest.mark.parametrize("windows", [
    [(None, 200)], [(0, None)], [(0, 200), (None, None)],
    [(-1, 200)], [(200, 200)], [(300, 200)], [(0, 3_600_001)],
    [(0, 200), (199, 300)], [(200, 300), (0, 100)],
    [(False, 100)], [(0.5, 100)], [(0, float("nan"))],
    [(i, i + 1) for i in range(501)],
])
def test_invalid_windows_are_rejected(windows):
    with pytest.raises(ValueError):
        validate_cue_windows(windows)


@pytest.mark.parametrize("value", [False, 1.5, "100"])
def test_api_does_not_coerce_timestamps(value):
    with pytest.raises(ValidationError):
        SpeechJobSegmentRequest(text="Hello", voiceId="default", startTimeMs=value, endTimeMs=1000)


def test_persisted_segment_and_public_payload_preserve_timing():
    segment = SpeechJobSegment(id="cue-1", index=0, text="Hello", voice_id="default",
                               voice_name="Narrator", assignment_kind="default",
                               start_time_ms=2800, end_time_ms=8000)
    assert _speech_segment_from_payload(asdict(segment)) == segment
    public = speech_job_segment_payload(segment)
    assert (public["startTimeMs"], public["endTimeMs"]) == (2800, 8000)
    old_payload = asdict(segment)
    del old_payload["start_time_ms"], old_payload["end_time_ms"]
    assert _speech_segment_from_payload(old_payload).start_time_ms is None


def test_timed_api_routes_and_revisions_keep_windows_and_validate_before_provider(tmp_path):
    from fastapi.testclient import TestClient
    from test_api import wait_for_speech_job
    from test_speech_revisions import make_service
    from voice_cloning.api import create_app
    from voice_cloning.providers import ProviderRegistry

    service, provider, assembly = make_service(tmp_path)
    timed_calls = []
    async def assemble_timed(paths, output, *, windows):
        timed_calls.append(windows)
        output.write_bytes(b"timed")
    assembly.assemble_timed = assemble_timed
    app = create_app(settings=service.settings, provider_registry=ProviderRegistry([provider]),
                     voice_cache=service.voice_cache, voice_library=service.voice_library, speech_job_service=service)
    with TestClient(app) as client:
        invalid = client.post("/api/speech/jobs", json={"text": "Hi", "defaultVoiceId": "default", "segments": [
            {"text": "Hi", "voiceId": "default", "startTimeMs": 1000, "endTimeMs": 999}
        ]})
        assert invalid.status_code == 422
        assert not provider.speech_requests
        assert not list(service.jobs_dir.iterdir())
        response = client.post("/api/speech/jobs", json={"text": "Hi", "defaultVoiceId": "default", "segments": [
            {"clientSegmentId": "cue-1", "text": "Hi", "voiceId": "default", "startTimeMs": 2800, "endTimeMs": 8000}
        ]})
        assert response.status_code == 202
        job = wait_for_speech_job(client, response.json()["job"]["id"])
        assert job["segments"][0]["startTimeMs"] == 2800
        revision = client.post(f"/api/speech/jobs/{job['id']}/revisions", json={"segments": [
            {"segmentId": "cue-1", "text": "Hello", "voiceId": "default", "voiceSettings": {}}
        ]})
        assert revision.status_code == 202
        revised = wait_for_speech_job(client, revision.json()["job"]["id"])
        assert revised["segments"][0]["endTimeMs"] == 8000
        assert timed_calls == [((2800, 8000),), ((2800, 8000),)]
        assert assembly.calls == []


@pytest.mark.parametrize("timed_index", [0, 1])
def test_rebuild_revalidates_all_restored_cues_before_choosing_assembly(tmp_path, timed_index):
    import asyncio
    from dataclasses import replace
    from test_speech_revisions import make_service, generate_base
    from voice_cloning.services.speech_audio import SpeechAudioProcessorError

    async def scenario():
        service, provider, assembly = make_service(tmp_path)
        job = await generate_base(service, provider, 2)
        segments = list(job.segments)
        segments[timed_index] = replace(segments[timed_index], start_time_ms=100, end_time_ms=1000)
        service._jobs[job.id] = replace(job, segments=tuple(segments))
        with pytest.raises(SpeechAudioProcessorError, match="Every timed speech segment"):
            await service._rebuild_result(job.id)
        assert len(assembly.calls) == 1
    asyncio.run(scenario())
