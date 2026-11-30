from dataclasses import replace
import hashlib
from pathlib import Path

from fastapi import HTTPException
import pytest
from pydantic import ValidationError

from voice_cloning.models import VoiceSample
from voice_cloning.voice_library import VoiceLibrary
from voice_cloning.voice_recipes import AcousticSettings, RecipeSource, VoiceDefinition
from test_persistence import make_settings


def sample(content=b"test audio"):
    return VoiceSample(content, "preview.wav", "audio/wav", hashlib.sha256(content).hexdigest())


def definition(asset, **kwargs):
    return VoiceDefinition(kind="shape", engine="qwen-mlx", model_id="qwen", model_revision="revision",
                           sources=(RecipeSource(voice_id=asset.id, sha256=asset.sha256),), **kwargs)


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -7, 7])
def test_acoustics_reject_invalid_pitch(value):
    with pytest.raises(ValidationError):
        AcousticSettings(pitch_semitones=value)


def test_definition_validates_identity_and_version():
    base = dict(kind="blend", engine="qwen-mlx", model_id="qwen", model_revision="revision",
                sources=[dict(voiceId="a", sha256="a" * 64), dict(voiceId="b", sha256="b" * 64)])
    d = VoiceDefinition.model_validate(base)
    assert VoiceDefinition.model_validate(d.payload()) == d
    for change in [dict(schemaVersion=2), dict(engine="elevenlabs"), dict(sources=base["sources"][:1]),
                   dict(sources=[base["sources"][0]] * 2), dict(weightB=2), dict(unknown=True)]:
        with pytest.raises(ValidationError):
            VoiceDefinition.model_validate({**base, **change})
    with pytest.raises(ValidationError):
        d.weight_b = .5


def test_manifest_recipe_round_trip_retention_and_no_preview_cloning(tmp_path):
    settings = make_settings(tmp_path)
    library = VoiceLibrary(settings)
    source = library.add_processed_sample("Source", sample(), ())
    recipe = definition(source, acoustics=AcousticSettings(pitch_semitones=2))
    saved = library.add_processed_sample("Shaped", sample(b"rendered preview"), (), voice_definition=recipe)
    restarted = VoiceLibrary(settings)
    assert restarted.get_asset(saved.id).voice_definition == recipe
    restarted.update_asset(saved.id, name="Renamed")
    assert restarted.get_asset(saved.id).voice_definition == recipe
    assert restarted.list_payload()["voices"][1]["voiceDefinition"]["acoustics"]["pitchSemitones"] == 2
    with pytest.raises(HTTPException, match="recipe engine"):
        restarted.get_sample(saved.id)
    with pytest.raises(HTTPException) as error:
        restarted.delete_asset(source.id)
    assert error.value.status_code == 409
    assert restarted.resolve_asset_path(source).exists()
    restarted.delete_asset(saved.id)
    restarted.delete_asset(source.id)


def test_manifest_recipe_failure_cleans_preview_and_keeps_sources(tmp_path, monkeypatch):
    library = VoiceLibrary(make_settings(tmp_path))
    source = library.add_processed_sample("Source", sample(), ())
    before = library.manifest_path.read_bytes()
    def fail(_):
        raise OSError("disk full")
    monkeypatch.setattr(library, "_write_manifest", fail)
    with pytest.raises(OSError):
        library.add_processed_sample("Failed", sample(b"preview"), (), voice_definition=definition(source))
    assert library.manifest_path.read_bytes() == before
    assert not (library.assets_dir / "failed.wav").exists()
    assert library.resolve_asset_path(source).exists()


def test_recipe_rejects_changed_and_nested_sources(tmp_path):
    library = VoiceLibrary(make_settings(tmp_path))
    source = library.add_processed_sample("Source", sample(), ())
    recipe = definition(source)
    derived = library.add_processed_sample("Derived", sample(b"preview"), (), voice_definition=recipe)
    with pytest.raises(HTTPException, match="original library"):
        library.add_processed_sample("Nested", sample(), (), voice_definition=definition(derived))
    library.resolve_asset_path(source).write_bytes(b"changed source")
    with pytest.raises(HTTPException, match="source sample changed"):
        library.add_processed_sample("Stale", sample(), (), voice_definition=recipe)
    assert not (library.assets_dir / "stale.wav").exists()
