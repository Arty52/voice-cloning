from dataclasses import replace
import hashlib
from pathlib import Path

from fastapi import HTTPException
import pytest
from pydantic import ValidationError

from voice_cloning.models import VoiceSample
from voice_cloning.voice_library import VoiceLibrary
from voice_cloning.voice_recipes import AcousticSettings, RecipeSource, VoiceDefinition
from voice_cloning.persistence.database import Base, create_database_engine, create_session_factory, unit_of_work
from voice_cloning.persistence.postgres_voice_library import PostgresVoiceLibrary
from voice_cloning.persistence.voices import SqlAlchemyVoiceRepository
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


def postgres_library(tmp_path):
    engine = create_database_engine(f"sqlite+pysqlite:///{tmp_path / 'voices.sqlite'}")
    from sqlalchemy import event
    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")
    Base.metadata.create_all(engine)
    return PostgresVoiceLibrary(make_settings(tmp_path), create_session_factory(engine))


def test_database_recipe_round_trip_and_references(tmp_path):
    from sqlalchemy.exc import IntegrityError
    library = postgres_library(tmp_path)
    source = library.add_processed_sample("Source", sample(), ())
    recipe = definition(source)
    saved = library.add_processed_sample("Shaped", sample(b"preview"), (), voice_definition=recipe)
    assert library.get_asset(saved.id).voice_definition == recipe
    with pytest.raises(HTTPException, match="saved Voice Lab recipe"):
        library.delete_asset(source.id)
    with pytest.raises(IntegrityError):
        with unit_of_work(library.session_factory) as session:
            SqlAlchemyVoiceRepository(session).delete_asset(source.id)
    with pytest.raises(ValueError, match="immutable"):
        with unit_of_work(library.session_factory) as session:
            SqlAlchemyVoiceRepository(session).save_asset(replace(saved, voice_definition=None))
    library.update_asset(saved.id, name="Renamed")
    assert library.get_asset(saved.id).voice_definition == recipe
    library.delete_asset(saved.id)
    library.delete_asset(source.id)
    assert library.list_assets() == []


def test_database_recipe_commit_failure_cleans_files(tmp_path, monkeypatch):
    from sqlalchemy.orm import Session
    library = postgres_library(tmp_path)
    source = library.add_processed_sample("Source", sample(), ())
    original_commit = Session.commit
    def fail(session):
        # Read-only source-validation transactions still succeed.
        if session.new or session.dirty:
            raise RuntimeError("commit failed")
        original_commit(session)
    monkeypatch.setattr(Session, "commit", fail)
    with pytest.raises(RuntimeError, match="commit failed"):
        library.add_processed_sample("Failed", sample(b"preview"), (), voice_definition=definition(source))
    assert not (library.assets_dir / "failed.wav").exists()
    assert library.resolve_asset_path(source).exists()
    assert [a.id for a in library.list_assets()] == [source.id]


def test_manifest_recipe_import_is_idempotent(tmp_path):
    settings = make_settings(tmp_path)
    manifest = VoiceLibrary(settings)
    source = manifest.add_processed_sample("Source", sample(), ())
    saved = manifest.add_processed_sample("Derived", sample(b"preview"), (), voice_definition=definition(source))
    database = postgres_library(tmp_path)
    database.import_manifest()
    database.import_manifest()
    assert len(database.list_assets()) == 2
    assert database.get_asset(saved.id).voice_definition == saved.voice_definition


@pytest.mark.parametrize("kind", ["shape", "blend"])
def test_manifest_recipe_import_remaps_conflicting_source_ids(tmp_path, monkeypatch, kind):
    manifest = VoiceLibrary(make_settings(tmp_path))
    source = manifest.add_processed_sample("Source", sample(), ())
    recipe = definition(source)
    if kind == "blend":
        partner = manifest.add_processed_sample("Partner", sample(b"partner"), ())
        recipe = recipe.model_copy(update={"kind": "blend", "sources": (*recipe.sources, RecipeSource(voice_id=partner.id, sha256=partner.sha256))})
    saved = manifest.add_processed_sample("Derived", sample(b"preview"), (), voice_definition=recipe)
    database = postgres_library(tmp_path)
    existing = replace(source, file_path="existing.wav", sha256=hashlib.sha256(b"existing").hexdigest())
    (database.assets_dir / existing.file_path).write_bytes(b"existing")
    with unit_of_work(database.session_factory) as session:
        SqlAlchemyVoiceRepository(session).save_asset(existing)
    # A manifest's file order must not determine whether its dependencies import.
    original_list = VoiceLibrary.list_assets
    monkeypatch.setattr(VoiceLibrary, "list_assets", lambda self: list(reversed(original_list(self))))

    report = database.import_manifest()
    imported_id = f"{source.id}-import-{source.sha256[:8]}"
    imported_recipe = database.get_asset(saved.id).voice_definition
    assert report.renamed_conflicts == 1
    assert imported_recipe.sources[0] == RecipeSource(voice_id=imported_id, sha256=source.sha256)
    assert database.get_asset(source.id).sha256 == existing.sha256
    assert database.import_manifest().already_imported == (3 if kind == "blend" else 2)
    assert database.get_asset(saved.id).voice_definition == imported_recipe
    with pytest.raises(HTTPException, match="saved Voice Lab recipe"):
        database.delete_asset(imported_id)


@pytest.mark.parametrize("value", [{}, [], "", False])
def test_empty_recipe_json_is_not_treated_as_a_raw_voice(tmp_path, value):
    from voice_cloning.persistence.models import VoiceRecord
    manifest = VoiceLibrary(make_settings(tmp_path))
    asset = manifest.add_processed_sample("Source", sample(), ())
    payload = manifest._asset_to_payload(asset)
    with pytest.raises(ValidationError):
        manifest._asset_from_payload({**payload, "voiceDefinition": value})
    database = postgres_library(tmp_path)
    source = database.add_processed_sample("Database Source", sample(), ())
    with unit_of_work(database.session_factory) as session:
        session.get(VoiceRecord, source.id).voice_definition = value
    with pytest.raises(ValidationError):
        database.get_asset(source.id)
