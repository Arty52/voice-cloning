import asyncio
from dataclasses import replace
from types import SimpleNamespace

import pytest

from test_api import FakeElevenLabsProvider, make_settings
from voice_cloning.cache import VoiceCache
from voice_cloning.samples import sample_hash
from voice_cloning.elevenlabs_management import RemoteVoice
from voice_cloning.models import VoiceClone
from voice_cloning.providers import ProviderError
from voice_cloning.services.cloud_voices import CloudVoiceCoordinator
from voice_cloning.voice_library import VoiceLibrary


class ManagedProvider(FakeElevenLabsProvider):
    def __init__(self, settings, limit=2):
        super().__init__()
        self.bind_settings(settings)
        self.management = self
        self.remote = {}
        self.deleted = []
        self.operations = 0
        self.limit = limit
        self.exhausted = False
        self.verify = False
        self.lost_response = False

    async def account_id(self, key):
        return "account"

    async def list_voices(self, key):
        return list(self.remote.values())

    async def get_voice(self, voice_id, key):
        return self.remote.get(voice_id)

    async def delete_voice(self, voice_id, key):
        self.deleted.append(voice_id)
        del self.remote[voice_id]

    async def get_subscription(self, api_key=None):
        return replace(self.subscription, voice_slots_used=len(self.remote), voice_limit=self.limit,
                       voice_add_edit_counter=self.operations, max_voice_add_edits=self.operations if self.exhausted else 1000,
                       can_use_instant_voice_cloning=True)

    async def create_voice(self, sample, api_key=None, *, management_marker=None):
        assert len(self.remote) < self.limit
        self.operations += 1
        voice_id = f"cloud-{self.operations}"
        self.remote[voice_id] = RemoteVoice(voice_id, "Local clone " + sample.sha256[:12], management_marker, True, "cloned", self.verify, False)
        if self.lost_response:
            self.lost_response = False
            raise ProviderError("Lost response", 503)
        return VoiceClone(voice_id, self.verify)


def fixture(tmp_path, count=3, limit=2):
    settings = make_settings(tmp_path)
    library = VoiceLibrary(settings)
    base = library.list_assets()[0]
    assets = [base]
    for index in range(1, count):
        sample = replace(library.get_sample(base.id), content=f"sample-{index}".encode(), sha256=sample_hash(f"sample-{index}".encode()))
        assets.append(library.add_processed_sample(f"Voice {index}", sample, ()))
    provider = ManagedProvider(settings, limit)
    coordinator = CloudVoiceCoordinator(settings, library, VoiceCache(settings.storage_dir / "voice-cache.json"))
    return coordinator, provider, library, assets


async def generate(coordinator, provider, library, asset, run_id=None):
    async with coordinator.operation(provider, run_id=run_id):
        return await coordinator.synthesize(provider, library.get_sample(asset.id), "Hello", {}, provider.default_model_id)


def test_rotates_twelve_characters_without_exceeding_ten_slots(tmp_path):
    async def run():
        coordinator, provider, library, assets = fixture(tmp_path, 12, 10)
        originals = [library.get_sample(a.id) for a in assets]
        for asset in assets:
            await generate(coordinator, provider, library, asset)
        assert provider.operations == 12
        assert len(provider.remote) == 10
        assert len(provider.deleted) == 2
        assert [library.get_sample(a.id) for a in assets] == originals
        coordinator.close()
    asyncio.run(run())


def test_never_rotate_blocks_and_preferred_survives_normal(tmp_path):
    async def run():
        c, p, library, assets = fixture(tmp_path)
        first = await generate(c, p, library, assets[0])
        second = await generate(c, p, library, assets[1])
        library.update_asset(assets[0].id, cloud_retention="prefer")
        await generate(c, p, library, assets[2])
        assert p.deleted == [second[1].voice_id]
        for asset in assets:
            library.update_asset(asset.id, cloud_retention="never")
        with pytest.raises(ProviderError) as error:
            await generate(c, p, library, assets[1])
        assert error.value.code == "voice_capacity_blocked"
        assert first[1].voice_id in p.remote
        c.close()
    asyncio.run(run())


def test_verification_and_operation_limits_do_not_delete_other_clones(tmp_path):
    async def run():
        c, p, library, assets = fixture(tmp_path, limit=1)
        await generate(c, p, library, assets[0])
        p.exhausted = True
        with pytest.raises(ProviderError) as error:
            await generate(c, p, library, assets[1])
        assert error.value.code == "voice_operations_exhausted"
        assert not p.deleted
        p.exhausted = False
        p.verify = True
        with pytest.raises(ProviderError) as error:
            await generate(c, p, library, assets[1])
        assert error.value.code == "voice_verification_required"
        assert len(p.deleted) == 1
        with pytest.raises(ProviderError) as error:
            await generate(c, p, library, assets[2])
        assert error.value.code == "voice_capacity_blocked"
        assert len(p.deleted) == 1
        c.close()
    asyncio.run(run())


def test_lost_upload_response_is_reconciled_without_duplicate_clone(tmp_path):
    async def run():
        c, p, library, assets = fixture(tmp_path)
        p.lost_response = True
        with pytest.raises(ProviderError):
            await generate(c, p, library, assets[0])
        assert p.operations == 1
        await generate(c, p, library, assets[0])
        assert p.operations == 1
        c.close()
    asyncio.run(run())


def test_account_queue_cancellation_and_usage_deduplication(tmp_path):
    async def run():
        c, p, library, assets = fixture(tmp_path)
        entered, release = asyncio.Event(), asyncio.Event()
        async def first():
            async with c.operation(p):
                entered.set()
                await release.wait()
        holder = asyncio.create_task(first())
        await entered.wait()
        queued = asyncio.create_task(generate(c, p, library, assets[0]))
        await asyncio.sleep(0)
        assert not p.operations
        queued.cancel()
        with pytest.raises(asyncio.CancelledError):
            await queued
        release.set()
        await holder
        await generate(c, p, library, assets[0], "job")
        await generate(c, p, library, assets[0], "job")
        voice = c.store.account("account").voices[library.get_sample(assets[0].id).sha256]
        assert sum(map(len, voice.usage.values())) == 1
        c.close()
    asyncio.run(run())
