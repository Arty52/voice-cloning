"""Provider-independent validation for absolute subtitle cue windows."""
from collections.abc import Sequence

MAX_TIMELINE_MS = 3_600_000
MAX_TIMED_SEGMENTS = 500


def validate_cue_windows(windows: Sequence[tuple[int | None, int | None]]) -> bool:
    """Return whether the job is timed; reject partial, unordered or overlapping cues."""
    if all(start is None and end is None for start, end in windows):
        return False
    if len(windows) > MAX_TIMED_SEGMENTS:
        raise ValueError(f"Timed speech supports at most {MAX_TIMED_SEGMENTS} cues.")
    previous_end = 0
    for index, (start, end) in enumerate(windows, 1):
        if type(start) is not int or type(end) is not int:
            raise ValueError("Every timed speech segment must have integer startTimeMs and endTimeMs.")
        if start < 0 or end <= start or end > MAX_TIMELINE_MS:
            raise ValueError(f"Cue {index} must have a positive duration within a one-hour timeline.")
        if start < previous_end:
            raise ValueError(f"Cue {index} overlaps or precedes the previous cue. Use ordered, non-overlapping cues.")
        previous_end = end
    return True
