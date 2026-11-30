import asyncio
from array import array
import math
from pathlib import Path
import shutil
import subprocess
import wave

import pytest

from test_speech_audio import make_settings
from voice_cloning.services.speech_audio import SpeechAudioProcessor
from voice_cloning.services.timed_speech_audio import SAMPLE_RATE, tempo_filters


def write_tone(path: Path, seconds: float):
    samples = array("h", (int(12000 * math.sin(2 * math.pi * 440 * i / SAMPLE_RATE)) for i in range(round(seconds * SAMPLE_RATE))))
    with wave.open(str(path), "wb") as audio:
        audio.setparams((1, 2, SAMPLE_RATE, 0, "NONE", "not compressed"))
        audio.writeframes(samples.tobytes())


def test_tempo_chain_preserves_pitch_without_sample_skipping():
    assert tempo_filters(1) == []
    assert tempo_filters(5) == ["atempo=2", "atempo=2", "atempo=1.2500000000"]


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="FFmpeg integration test")
def test_real_audio_has_absolute_cue_starts_silence_and_fitted_speech(tmp_path):
    first, second = tmp_path / "first.wav", tmp_path / "second.wav"
    write_tone(first, 0.2)
    write_tone(second, 1.6)
    output = tmp_path / "result.mp3"
    settings = make_settings(tmp_path, ffmpeg_command=Path(shutil.which("ffmpeg")), timeout_seconds=10)
    asyncio.run(SpeechAudioProcessor(settings).assemble_timed((first, second), output, windows=((300, 800), (1100, 1500))))
    decoded = tmp_path / "result.wav"
    subprocess.run([settings.sample_processing_ffmpeg_command, "-v", "error", "-i", str(output), str(decoded)], check=True)
    with wave.open(str(decoded), "rb") as audio:
        samples = array("h", audio.readframes(audio.getnframes()))
    assert abs(len(samples) / SAMPLE_RATE - 1.5) < 0.002
    def amplitude(start, end):
        window = samples[round(start * SAMPLE_RATE):round(end * SAMPLE_RATE)]
        return sum(abs(v) for v in window) / len(window)
    assert amplitude(0.02, 0.28) < 10
    assert amplitude(0.32, 0.46) > 1000
    assert amplitude(0.6, 1.08) < 10
    assert amplitude(1.12, 1.46) > 1000
    # Speeding the second cue up fourfold must not transpose the 440Hz tone.
    region = samples[round(1.12 * SAMPLE_RATE):round(1.42 * SAMPLE_RATE)]
    crossings = sum(a <= 0 < b for a, b in zip(region, region[1:]))
    assert 430 < crossings / 0.3 < 450
    assert not list(tmp_path.glob("timed-*"))


def test_timed_assembly_cleans_intermediates_on_cancellation(tmp_path, monkeypatch):
    async def canceled(*args):
        raise asyncio.CancelledError()
    monkeypatch.setattr("voice_cloning.services.timed_speech_audio._ffmpeg", canceled)
    settings = make_settings(tmp_path, ffmpeg_command=tmp_path / "unused")
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(SpeechAudioProcessor(settings).assemble_timed((tmp_path / "source",), tmp_path / "result.mp3", windows=((0, 1000),)))
    assert not list(tmp_path.glob("timed-*"))
