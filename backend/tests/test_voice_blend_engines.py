from dataclasses import asdict
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from voice_lab.blending import blend_vectors, conditioned_speaker
from voice_lab.catalog import QWEN, artifacts_for, prepared_path
from voice_lab.engines import create_engine
from voice_lab.media import audio_metrics, normalize_source


def test_blend_preserves_endpoints_and_does_not_mutate_sources():
    a, b = [2.0, -4.0], [6.0, 8.0]
    assert blend_vectors(a, b, 0) == a
    assert blend_vectors(a, b, 1) == b
    assert blend_vectors(a, b, 0) is not a
    assert blend_vectors(a, b, 0.25) == [3.0, -1.0]
    assert (a, b) == ([2.0, -4.0], [6.0, 8.0])


@pytest.mark.parametrize("weight", [-0.1, 1.1, float("nan"), float("inf"), True])
def test_blend_rejects_invalid_weights(weight):
    with pytest.raises(ValueError):
        blend_vectors([1.0], [2.0], weight)


@pytest.mark.parametrize("a,b", [([], []), ([1], [1, 2]), ([float("nan")], [1]), ([1], [float("inf")])])
def test_blend_rejects_invalid_embeddings(a, b):
    with pytest.raises(ValueError):
        blend_vectors(a, b, 0.5)


def test_embedding_shim_is_instance_scoped_and_restores_after_failure():
    original = lambda *args: "original"
    model = SimpleNamespace(extract_speaker_embedding=original)
    unrelated = SimpleNamespace(extract_speaker_embedding=original)
    with pytest.raises(RuntimeError), conditioned_speaker(model, [1, 2]):
        assert model.extract_speaker_embedding("audio") == [1, 2]
        assert unrelated.extract_speaker_embedding("audio") == "original"
        raise RuntimeError("generation failed")
    assert model.extract_speaker_embedding is original


def test_model_readiness_requires_revision_and_all_required_files(tmp_path):
    path = QWEN.path(tmp_path)
    path.mkdir(parents=True)
    marker = path / ".prepared.json"
    marker.write_text(json.dumps(asdict(QWEN)))
    with pytest.raises(ValueError, match="Prepare"):
        prepared_path(tmp_path, QWEN)
    for file in QWEN.required_files:
        target = path / file
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"model")
    assert prepared_path(tmp_path, QWEN) == path
    marker.write_text('{"revision":"different"}')
    with pytest.raises(ValueError, match="revision"):
        prepared_path(tmp_path, QWEN)


def test_unsupported_engine_does_not_load_any_model(tmp_path):
    with pytest.raises(ValueError, match="Unsupported"):
        create_engine("unknown", tmp_path)
    with pytest.raises(ValueError, match="Unsupported"):
        artifacts_for("unknown")


def test_measurements_detect_clipping_and_do_not_normalize_it_away():
    result = audio_metrics([0, 1.2, -1, 0.4], 4)
    assert result["clippedSamples"] == 2
    assert result["peak"] == 1.2
    assert result["durationSeconds"] == 1
    assert not result["silent"]
    assert audio_metrics([0, 0], 2)["silent"]


@pytest.mark.parametrize("samples", [[], [float("nan")], [float("inf")]])
def test_measurements_fail_on_invalid_output(samples):
    with pytest.raises(ValueError):
        audio_metrics(samples, 24000)


def test_failed_normalization_does_not_keep_partial_file(tmp_path):
    output = tmp_path / "prepared.wav"
    output.write_bytes(b"partial")
    with pytest.raises(ValueError, match="Could not prepare"):
        normalize_source(Path("private-source.wav"), output, ffmpeg="/does/not/exist")
    assert not output.exists()


@pytest.mark.parametrize("engine", ["qwen-mlx", "openvoice-v2"])
def test_missing_optional_engine_packages_have_actionable_errors(tmp_path, monkeypatch, engine):
    from importlib.metadata import PackageNotFoundError
    def missing(*args):
        raise PackageNotFoundError("missing")
    monkeypatch.setattr("voice_lab.engines.version", missing)
    monkeypatch.setattr("voice_lab.engines.distribution", missing)
    with pytest.raises(ValueError, match="requires|Install"):
        create_engine(engine, tmp_path)


def test_non_file_source_is_rejected_before_ffmpeg(tmp_path, monkeypatch):
    def unexpected(*args, **kwargs):
        raise AssertionError("FFmpeg must not receive a directory")
    monkeypatch.setattr("voice_lab.media.subprocess.run", unexpected)
    with pytest.raises(ValueError, match="Could not prepare"):
        normalize_source(tmp_path, tmp_path / "output.wav")
