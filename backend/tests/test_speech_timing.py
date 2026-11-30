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
