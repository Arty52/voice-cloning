"""Assemble subtitle speech on an absolute timeline using lossless intermediate audio."""
from pathlib import Path
from tempfile import TemporaryDirectory
import wave

from ..config import Settings
from .speech_audio import SpeechAudioProcessorError, _escape_ffconcat_path, _run_external_command
from .speech_timing import validate_cue_windows

SAMPLE_RATE = 48_000


async def assemble_timed_speech(
    settings: Settings,
    segment_paths: tuple[Path, ...],
    output_path: Path,
    windows: tuple[tuple[int, int], ...],
) -> None:
    if not segment_paths or len(segment_paths) != len(windows):
        raise SpeechAudioProcessorError("Timed speech requires one window per segment.", 422)
    try:
        validate_cue_windows(windows)
    except ValueError as exc:
        raise SpeechAudioProcessorError(str(exc), 422) from exc
    output_path.parent.mkdir(parents=True, exist_ok=True)
    # Sequential conversion bounds open inputs and memory, even for large cue lists.
    with TemporaryDirectory(prefix="timed-", dir=output_path.parent) as directory:
        work = Path(directory)
        slots: list[Path] = []
        previous_end = 0
        for index, (source, (start, end)) in enumerate(zip(segment_paths, windows, strict=True)):
            decoded = work / "decoded.wav"
            await _ffmpeg(settings, ["-i", str(source), "-vn", "-ac", "1", "-ar", str(SAMPLE_RATE), "-c:a", "pcm_s16le", str(decoded)])
            try:
                with wave.open(str(decoded), "rb") as audio:
                    frames = audio.getnframes()
            except (OSError, EOFError, wave.Error) as exc:
                raise SpeechAudioProcessorError("Could not decode a timed speech segment.", 502) from exc
            if frames <= 0:
                raise SpeechAudioProcessorError(f"Cue {index + 1} has no generated audio.", 502)
            target_frames = (end - start) * SAMPLE_RATE // 1000
            filters = tempo_filters(max(1.0, frames / target_frames))
            # Sample counts avoid rounding drift. Silence fills the rest of each cue;
            # adelay supplies its leading gap, including silence before the first cue.
            filters.extend(["apad", f"atrim=end_sample={target_frames}", f"adelay={start - previous_end}:all=1"])
            slot = work / f"cue-{index}.wav"
            await _ffmpeg(settings, ["-i", str(decoded), "-af", ",".join(filters), "-c:a", "pcm_s16le", str(slot)])
            slots.append(slot)
            previous_end = end
        manifest = work / "concat.txt"
        manifest.write_text("\n".join(["ffconcat version 1.0", *(f"file '{_escape_ffconcat_path(path)}'" for path in slots)]), encoding="utf-8")
        await _ffmpeg(settings, ["-f", "concat", "-safe", "0", "-i", str(manifest), "-c:a", "libmp3lame", "-f", "mp3", str(output_path)])
        if not output_path.is_file():
            raise SpeechAudioProcessorError("FFmpeg did not produce timed speech audio.", 502)


def tempo_filters(factor: float) -> list[str]:
    """Chain factors <=2 to preserve samples and pitch at large speed-ups."""
    filters: list[str] = []
    while factor > 2:
        filters.append("atempo=2")
        factor /= 2
    if factor > 1:
        filters.append(f"atempo={factor:.10f}")
    return filters


async def _ffmpeg(settings: Settings, args: list[str]) -> None:
    await _run_external_command(
        [settings.sample_processing_ffmpeg_command, "-y", *args],
        "ffmpeg", settings.sample_processing_timeout_seconds,
    )
