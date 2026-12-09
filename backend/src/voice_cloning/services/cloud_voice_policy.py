from datetime import UTC, datetime
from .cloud_voice_store import CloudVoice


def eviction_order(voices: list[CloudVoice], retention: dict[str, str], now: datetime | None = None) -> list[CloudVoice]:
    """Only order confirmed, idle candidates supplied by the coordinator."""
    now = now or datetime.now(UTC)
    levels = {"normal": 0, "prefer": 1}
    candidates = [voice for voice in voices if retention.get(voice.sample_hash) in levels]
    return sorted(candidates, key=lambda voice: (
        levels[retention[voice.sample_hash]], voice.frequency(now), voice.last_used_at,
        voice.created_at, voice.voice_id or "",
    ))
