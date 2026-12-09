from datetime import UTC, datetime, timedelta
from voice_cloning.services.cloud_voice_store import CloudVoice
from voice_cloning.services.cloud_voice_policy import eviction_order


def test_frequency_ages_and_deduplicates_resumed_runs():
    now = datetime(2026, 12, 9, tzinfo=UTC)
    voice = CloudVoice(sample_hash="a")
    voice.record_use("old", now - timedelta(days=30))
    voice.record_use("run", now - timedelta(days=1))
    voice.record_use("run", now)
    assert voice.frequency(now) == 1
    assert len(voice.usage) == 1
    voice.record_use("regeneration", now)
    assert voice.frequency(now) == 2
    voice.voice_id = "replacement"
    assert voice.frequency(now) == 2


def test_retention_precedes_frequency_and_unknown_is_protected():
    now = datetime.now(UTC)
    normal = CloudVoice(sample_hash="normal", voice_id="n")
    normal.record_use("frequent", now)
    preferred = CloudVoice(sample_hash="preferred", voice_id="p")
    pinned = CloudVoice(sample_hash="pinned", voice_id="x")
    unknown = CloudVoice(sample_hash="unknown", voice_id="u")
    assert eviction_order([preferred, pinned, normal, unknown], {"normal": "normal", "preferred": "prefer", "pinned": "never"}, now) == [normal, preferred]
