"""Run numerical acoustic acceptance checks in the optional native environment."""
import argparse
import json
from pathlib import Path

from .dsp import DspSettings, process_samples


def verify(root):
    import numpy as np
    sr = 24000
    t = np.arange(sr * 3) / sr
    tone = (.2 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
    assert np.array_equal(process_samples(tone, sr, DspSettings(), root), tone), "Bypass changed samples"
    def peak_frequency(audio, low=100, high=500):
        middle = audio[sr // 2:-sr // 2]
        spectrum = np.abs(np.fft.rfft(middle * np.hanning(len(middle))))
        frequencies = np.fft.rfftfreq(len(middle), 1 / sr)
        candidates = np.flatnonzero((frequencies >= low) & (frequencies <= high))
        return float(frequencies[candidates[np.argmax(spectrum[candidates])]])
    measurements = {}
    for semitones in [-6, 6]:
        output = process_samples(tone, sr, DspSettings(pitchSemitones=semitones), root)
        actual = peak_frequency(output)
        expected = 220 * 2 ** (semitones / 12)
        assert abs(actual / expected - 1) < .02, (actual, expected)
        assert len(output) == len(tone)
        measurements[f"pitch{semitones}Hz"] = actual
    for pace in [.75, 1.25]:
        output = process_samples(tone, sr, DspSettings(pace=pace), root)
        assert abs(len(output) - len(tone) / pace) <= 1
        assert abs(peak_frequency(output) / 220 - 1) < .02
        measurements[f"pace{pace}Seconds"] = len(output) / sr
    vowel = np.zeros_like(t)
    for harmonic in range(1, 90):
        frequency = harmonic * 120
        envelope = sum(np.exp(-.5 * ((frequency - f) / width) ** 2) for f, width in [(600, 130), (1500, 180), (2500, 230)])
        vowel += envelope * np.sin(2 * np.pi * frequency * t)
    vowel = (.2 * vowel / np.max(np.abs(vowel))).astype(np.float32)
    for shift in [-3, 3]:
        output = process_samples(vowel, sr, DspSettings(formantSemitones=shift), root)
        peak = peak_frequency(output, 350, 1000)
        assert (peak < 590 if shift < 0 else peak > 610), (shift, peak)
        measurements[f"formant{shift}PeakHz"] = peak
    bright = (.1 * np.sin(2 * np.pi * 8000 * t)).astype(np.float32)
    boosted = process_samples(bright, sr, DspSettings(brightnessDb=6), root)
    ratio = float(np.sqrt(np.mean(boosted[sr:-sr] ** 2) / np.mean(bright[sr:-sr] ** 2)))
    assert 1.8 < ratio < 2.1, ratio
    measurements["brightness6DbAmplitudeRatio"] = ratio
    loud = process_samples(tone * 4.9, sr, DspSettings(pitchSemitones=6, formantSemitones=3, brightnessDb=6, pace=.75), root)
    assert np.isfinite(loud).all() and np.max(np.abs(loud)) < 1
    assert np.isfinite(process_samples(np.zeros(sr), sr, DspSettings(pitchSemitones=6), root)).all()
    measurements["passed"] = True
    return measurements


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("storage/voice-lab-worker"))
    print(json.dumps(verify(parser.parse_args().root.resolve()), indent=2))
