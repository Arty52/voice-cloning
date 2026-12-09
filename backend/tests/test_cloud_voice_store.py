from datetime import UTC, datetime, timedelta
import json

import pytest

from voice_cloning.services.cloud_voice_store import CloudVoiceStore, CloudVoice, RegistryError


def test_registry_ownership_survives_cache_clear_and_reopen(tmp_path):
    path = tmp_path / "registry.json"
    cache = tmp_path / "voice-cache.json"
    cache.write_text(json.dumps({"voices": {"hash": {"voice_id": "legacy"}}}))
    store = CloudVoiceStore(path)
    store.import_cache(cache)
    store.account("account").voices["hash"] = CloudVoice(sample_hash="hash", voice_id="new", managed=True)
    store.save()
    cache.unlink()
    store.close()
    restored = CloudVoiceStore(path)
    assert restored.account("account").voices["hash"].managed
    assert restored.state.candidates["default"]["hash"]["voice_id"] == "legacy"
    restored.close()


def test_registry_refuses_second_owner_and_corrupt_state(tmp_path):
    path = tmp_path / "registry.json"
    first = CloudVoiceStore(path)
    first.claim()
    with pytest.raises(RegistryError):
        CloudVoiceStore(path).claim()
    first.close()
    path.write_text("broken")
    with pytest.raises(RegistryError):
        CloudVoiceStore(path).claim()
    assert path.read_text() == "broken"


def test_atomic_write_failure_keeps_previous_state(tmp_path, monkeypatch):
    store = CloudVoiceStore(tmp_path / "registry.json")
    store.claim()
    original = store.path.read_bytes()
    monkeypatch.setattr("voice_cloning.services.cloud_voice_store.os.replace", lambda *_: (_ for _ in ()).throw(OSError()))
    with pytest.raises(RegistryError):
        store.save()
    assert store.path.read_bytes() == original
    assert not list(tmp_path.glob("*.tmp"))
    store.close()


def test_failed_initial_save_releases_claim_for_retry(tmp_path, monkeypatch):
    store = CloudVoiceStore(tmp_path / 'registry.json')
    with monkeypatch.context() as patch:
        patch.setattr('voice_cloning.services.cloud_voice_store.os.replace', lambda *_: (_ for _ in ()).throw(OSError('disk full')))
        with pytest.raises(RegistryError):
            store.claim()
    assert store._lock is None
    replacement = CloudVoiceStore(store.path)
    replacement.claim()
    replacement.close()
    store.claim()
    assert store.path.exists()
    store.close()
