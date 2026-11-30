"""Bounded local source preparation and measurements without ML imports."""
from array import array
from hashlib import sha256
import math
from pathlib import Path
import subprocess
import sys
import wave


def fingerprint(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def normalize_source(source: Path, destination: Path, ffmpeg: str = "ffmpeg") -> dict:
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        if not source.is_file():
            raise OSError("A regular source file is required.")
        original_fingerprint = fingerprint(source)
        subprocess.run(
            [ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
             "-i", str(source), "-t", "20", "-ac", "1", "-ar", "24000",
             "-c:a", "pcm_s16le", str(destination)],
            check=True, capture_output=True, timeout=120,
        )
        with wave.open(str(destination), "rb") as audio:
            samples = array("h", audio.readframes(audio.getnframes()))
            duration = audio.getnframes() / audio.getframerate()
        if sys.byteorder != "little":
            samples.byteswap()
        if duration < 3 or not samples or max(abs(x) for x in samples) < 32:
            destination.unlink(missing_ok=True)
            raise ValueError("Source must contain at least three seconds of non-silent audio.")
        if fingerprint(source) != original_fingerprint:
            destination.unlink(missing_ok=True)
            raise ValueError("Source changed during preparation; retry with a stable file.")
        prepared_fingerprint = fingerprint(destination)
    except (subprocess.SubprocessError, wave.Error, OSError) as exc:
        destination.unlink(missing_ok=True)
        raise ValueError("Could not prepare source audio; check FFmpeg and the source file.") from exc
    return {"originalSha256": original_fingerprint, "preparedSha256": prepared_fingerprint,
            "durationSeconds": duration, "sampleRateHz": 24000, "excerptStartSeconds": 0}


def audio_metrics(samples, sample_rate: int) -> dict:
    values = [float(value) for value in samples]
    if sample_rate <= 0 or not values or any(not math.isfinite(value) for value in values):
        raise ValueError("Engine produced empty or non-finite audio.")
    peak = max(abs(value) for value in values)
    rms = math.sqrt(sum(value * value for value in values) / len(values))
    return {"durationSeconds": len(values) / sample_rate, "sampleRateHz": sample_rate,
            "peak": peak, "rms": rms,
            "clippedSamples": sum(abs(value) >= 1 for value in values),
            "silent": rms < 0.0001}
