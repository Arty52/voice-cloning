"""Bounded native acoustic rendering with exact bypass and measured output."""
import ctypes
import hashlib
import json
from pathlib import Path
import subprocess

from pydantic import BaseModel, ConfigDict, Field

from .dsp_setup import DSP_REVISION, REVISIONS, source_fingerprint


class DspSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)
    pitchSemitones: float = Field(default=0, ge=-6, le=6)
    formantSemitones: float = Field(default=0, ge=-3, le=3)
    brightnessDb: float = Field(default=0, ge=-6, le=6)
    pace: float = Field(default=1, ge=.75, le=1.25)


def binary_path(root: Path) -> Path:
    path = root / "dsp" / "voice-dsp.so"
    try:
        marker = json.loads((root / "dsp" / "build.json").read_text())
        valid = (marker["revision"] == DSP_REVISION and marker["sources"] == REVISIONS
                 and marker["adapterSha256"] == source_fingerprint()
                 and marker["binarySha256"] == hashlib.sha256(path.read_bytes()).hexdigest())
        if not valid:
            raise ValueError()
    except (OSError, ValueError, KeyError) as exc:
        raise ValueError("Build the pinned native DSP adapter before processing.") from exc
    return path


def process_samples(samples, sample_rate: int, settings: DspSettings, root: Path):
    import numpy as np
    values = np.ascontiguousarray(samples, dtype=np.float32)
    if values.ndim != 1 or not len(values) or not np.isfinite(values).all():
        raise ValueError("Expected non-empty finite mono audio.")
    if not 8000 <= sample_rate <= 192000 or len(values) > sample_rate * 600:
        raise ValueError("Audio exceeds the acoustic processing limits.")
    if settings == DspSettings():
        return values.copy()
    library = ctypes.CDLL(str(binary_path(root)))
    function = library.voice_dsp_process
    pointer = ctypes.POINTER(ctypes.c_float)
    function.argtypes = [pointer, ctypes.c_int, ctypes.c_int, ctypes.c_float, ctypes.c_float,
                         ctypes.c_float, ctypes.c_float, pointer, ctypes.c_int]
    function.restype = ctypes.c_int
    output = np.empty(round(len(values) / settings.pace) + 1, dtype=np.float32)
    count = function(values.ctypes.data_as(pointer), len(values), sample_rate,
                     settings.pitchSemitones, settings.formantSemitones, settings.brightnessDb,
                     settings.pace, output.ctypes.data_as(pointer), len(output))
    if count <= 0 or not np.isfinite(output[:count]).all():
        raise ValueError("Acoustic processing failed.")
    return output[:count]


def process_file(source: Path, output: Path, settings: DspSettings, root: Path):
    import soundfile as sf
    from .engines import _write_audio
    normalized = output.with_suffix(".decoded.wav")
    try:
        subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-i", str(source),
                        "-t", "601", "-ac", "1", "-ar", "24000", "-c:a", "pcm_f32le", str(normalized)],
                       check=True, capture_output=True, timeout=60)
        samples, sample_rate = sf.read(normalized, dtype="float32")
        return _write_audio(output, process_samples(samples, sample_rate, settings, root), sample_rate)
    finally:
        normalized.unlink(missing_ok=True)
