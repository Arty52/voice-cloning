import asyncio
from dataclasses import replace
import json
import time

import pytest

from voice_cloning.cache import VoiceCache
from voice_cloning.elevenlabs_remix import RemixCandidate, account_fingerprint
from voice_cloning.providers import ProviderRegistry, ProviderError
from voice_cloning.services.recipe_rendering import RecipeRenderer
from voice_cloning.services.voice_lab import VoiceLabService
from voice_cloning.services.voice_lab_contracts import LOCAL_MODEL_ID, LOCAL_MODEL_REVISION, PreviewRequest, SaveRecipeRequest
from voice_cloning.voice_lab_client import VoiceLabError
from voice_cloning.voice_library import VoiceLibrary
from voice_cloning.voice_recipes import ProviderBinding
from voice_lab.catalog import QWEN
from test_api import FakeElevenLabsProvider
from test_persistence import make_settings
from test_voice_recipes import sample


class FakeNative:
    def __init__(self):
        self.calls = []
        self.wait = False
        self.canceled = False
    async def capabilities(self):
        return {"ready": True, "dspReady": True}
    async def synthesize(self, text, sources, **kwargs):
        self.calls.append((text, sources, kwargs))
        if self.wait:
            try:
                await asyncio.sleep(30)
            except asyncio.CancelledError:
                self.canceled = True
                raise
        return b"rendered audio"
    async def process(self, audio, settings):
        return audio if settings.bypass else audio + b" shaped"


class FakeRemix:
    def __init__(self):
        self.promotions = 0
        self.fail = False
    async def previews(self, voice_id, prompt, text, strength, context):
        return (RemixCandidate("candidate", b"remix", "audio/mpeg", 4, account_fingerprint(context), time.time() + 1800),)
    async def promote(self, candidate, name, prompt, context):
        self.promotions += 1
        if self.fail:
            raise ProviderError("Provider connection lost", 503)
        return ProviderBinding(voice_id="remixed-provider-id", account_fingerprint=account_fingerprint(context))


def fixture(tmp_path):
    settings = make_settings(tmp_path)
    library = VoiceLibrary(settings)
    a = library.add_processed_sample("First", sample(b"first"), ())
    b = library.add_processed_sample("Second", sample(b"second"), ())
    provider = FakeElevenLabsProvider().bind_settings(settings)
    provider.remix = FakeRemix()
    native = FakeNative()
    service = VoiceLabService(RecipeRenderer(settings, library, VoiceCache(settings.storage_dir / "cache.json"), ProviderRegistry([provider]), native))
    return service, library, native, provider, a, b


async def complete(service, request, key=None):
    job = await service.start(request, key)
    await service.tasks[job["id"]]
    return service.payload(service.store.get(job["id"]))


def save_request(job, **kwargs):
    return SaveRecipeRequest(name="New Voice", candidate_id=job["candidates"][0]["id"], expected_fingerprint=job["fingerprint"], **kwargs)


def test_backend_catalog_matches_qualified_model():
    assert (LOCAL_MODEL_ID, LOCAL_MODEL_REVISION) == (QWEN.repository, QWEN.revision)


def test_blend_preview_save_reload_and_idempotency(tmp_path):
    async def run():
        service, library, native, provider, a, b = fixture(tmp_path)
        request = PreviewRequest(mode="blend", source_voice_id=a.id, second_voice_id=b.id, weight_b=.75, text="Hello")
        job = await complete(service, request)
        assert job["status"] == "success" and native.calls[0][2]["weight_b"] == .75
        raw, _ = service.audio(job["id"], job["candidates"][0]["id"])
        assert raw == b"rendered audio"
        saved = await service.save(job["id"], save_request(job, acoustics={"pitchSemitones": 2}))
        assert saved.voice_definition.weight_b == .75
        assert saved.voice_definition.acoustics.pitch_semitones == 2
        assert library.resolve_asset_path(saved).read_bytes() == b"rendered audio shaped"
        restarted = VoiceLabService(service.renderer)
        again = await restarted.save(job["id"], save_request(job, acoustics={"pitchSemitones": 2}))
        assert again.id == saved.id and len(library.list_assets()) == 3
        assert provider.created_samples == []
    asyncio.run(run())


def test_stale_source_or_fingerprint_rejected_before_save(tmp_path):
    async def run():
        service, library, _, _, a, _ = fixture(tmp_path)
        job = await complete(service, PreviewRequest(source_voice_id=a.id, text="Hello"))
        request = save_request(job)
        with pytest.raises(VoiceLabError, match="stale"):
            await service.save(job["id"], request.model_copy(update={"expected_fingerprint": "a" * 64}))
        library.resolve_asset_path(a).write_bytes(b"changed")
        with pytest.raises(VoiceLabError, match="source changed"):
            await service.save(job["id"], request)
        assert len(library.list_assets()) == 2
    asyncio.run(run())


def test_cancel_removes_artifacts_and_stops_render(tmp_path):
    async def run():
        service, _, native, _, a, _ = fixture(tmp_path)
        native.wait = True
        job = await service.start(PreviewRequest(source_voice_id=a.id, text="Hello"))
        await asyncio.sleep(0)
        await service.delete(job["id"])
        assert native.canceled and not service.store.jobs
        assert not (service.store.root / job["id"]).exists()
    asyncio.run(run())


def test_restart_and_audio_integrity_fail_closed(tmp_path):
    async def run():
        service, _, _, _, a, _ = fixture(tmp_path)
        job = await complete(service, PreviewRequest(source_voice_id=a.id, text="Hello"))
        candidate = service.store.get(job["id"])["candidates"][0]
        service.store.path(job["id"], candidate["filename"]).write_bytes(b"changed")
        with pytest.raises(VoiceLabError, match="audio changed"):
            service.audio(job["id"], candidate["id"])
        raw = service.store.get(job["id"])
        raw["status"] = "running"
        service.store.save(raw)
        restarted = VoiceLabService(service.renderer)
        assert restarted.store.get(job["id"])["status"] == "interrupted"
    asyncio.run(run())


def test_remix_keys_never_persist_and_binding_reused_after_local_failure(tmp_path, monkeypatch):
    async def run():
        service, library, _, provider, a, _ = fixture(tmp_path)
        job = await complete(service, PreviewRequest(mode="remix", engine="elevenlabs", source_voice_id=a.id,
            prompt="More warmth", text="An expressive preview passage. " * 5), "browser-secret")
        assert job["status"] == "success"
        assert "browser-secret" not in (service.store.root / job["id"] / "job.json").read_text()
        with pytest.raises(VoiceLabError, match="different"):
            service.authorized_job(job["id"], "other-key")
        original = library.add_processed_sample
        def fail(*args, **kwargs):
            raise OSError("disk full")
        monkeypatch.setattr(library, "add_processed_sample", fail)
        with pytest.raises(OSError):
            await service.save(job["id"], save_request(job), "browser-secret")
        monkeypatch.setattr(library, "add_processed_sample", original)
        saved = await service.save(job["id"], save_request(job), "browser-secret")
        assert saved.voice_definition.kind == "remix"
        assert provider.remix.promotions == 1
    asyncio.run(run())


def test_uncertain_promotion_is_not_retried(tmp_path):
    async def run():
        service, _, _, provider, a, _ = fixture(tmp_path)
        provider.remix.fail = True
        job = await complete(service, PreviewRequest(mode="remix", engine="elevenlabs", source_voice_id=a.id,
            prompt="More warmth", text="An expressive preview passage. " * 5), "browser-secret")
        with pytest.raises(ProviderError):
            await service.save(job["id"], save_request(job), "browser-secret")
        with pytest.raises(VoiceLabError, match="could not be confirmed"):
            await service.save(job["id"], save_request(job), "browser-secret")
        assert provider.remix.promotions == 1
    asyncio.run(run())


def test_save_recovers_after_library_commit_and_lost_receipt(tmp_path, monkeypatch):
    async def run():
        service, library, _, _, a, _ = fixture(tmp_path)
        job = await complete(service, PreviewRequest(source_voice_id=a.id, text="Hello"))
        original = service.store.save
        def fail_receipt(value):
            if value["saves"]:
                raise OSError("receipt unavailable")
            original(value)
        monkeypatch.setattr(service.store, "save", fail_receipt)
        with pytest.raises(OSError):
            await service.save(job["id"], save_request(job))
        assert len(library.list_assets()) == 3
        restarted = VoiceLabService(service.renderer)
        saved = await restarted.save(job["id"], save_request(job))
        assert saved.id == "new-voice" and len(library.list_assets()) == 3
    asyncio.run(run())


def test_close_cancels_and_awaits_all_pending_renders(tmp_path):
    async def run():
        service, _, native, _, a, b = fixture(tmp_path)
        native.wait = True
        jobs = [await service.start(PreviewRequest(mode="shape", source_voice_id=voice.id, text="Hello")) for voice in (a, b)]
        tasks = tuple(service.tasks.values())
        await asyncio.sleep(0)
        await service.close()
        assert all(task.done() for task in tasks)
        assert not service.tasks
        assert len(jobs) == 2
    asyncio.run(run())
