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
        assert c.store.account('account').operation_floor == 1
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


def test_repeated_cancel_drains_provider_before_another_account_job(tmp_path):
    async def run():
        c, p, library, assets = fixture(tmp_path, limit=1)
        entered, release = asyncio.Event(), asyncio.Event()
        original = p.create_speech
        async def slow(*args, **kwargs):
            entered.set()
            await release.wait()
            return await original(*args, **kwargs)
        p.create_speech = slow
        first = asyncio.create_task(generate(c, p, library, assets[0]))
        await entered.wait()
        first.cancel()
        await asyncio.sleep(0)
        first.cancel()
        second = asyncio.create_task(generate(c, p, library, assets[1]))
        for _ in range(5):
            await asyncio.sleep(0)
        assert not first.done() and not second.done()
        assert not p.deleted
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await first
        await second
        assert len(p.deleted) == 1
        c.close()
    asyncio.run(run())


@pytest.mark.parametrize('ambiguous', [False, True])
def test_failed_delete_keeps_local_assets_and_recovers_safely(tmp_path, ambiguous):
    async def run():
        c, p, library, assets = fixture(tmp_path, limit=1)
        await generate(c, p, library, assets[0])
        original = p.delete_voice
        async def fail(voice_id, key):
            if ambiguous:
                await original(voice_id, key)
            raise ProviderError('Deletion response failed', 503 if ambiguous else 403, code='provider_permission')
        p.delete_voice = fail
        with pytest.raises(ProviderError) as error:
            await generate(c, p, library, assets[1])
        assert error.value.code == ('voice_mutation_uncertain' if ambiguous else 'provider_permission')
        assert bool(c.store.account('account').pending) == ambiguous
        assert c.store.account('account').operation_floor == 1
        assert library.get_sample(assets[0].id).content
        p.delete_voice = original
        await generate(c, p, library, assets[1])
        assert len(p.deleted) == 1
        c.close()
    asyncio.run(run())


@pytest.mark.parametrize('managed', [False, True])
def test_only_confirmed_studio_legacy_clones_are_adopted_for_rotation(tmp_path, managed):
    from voice_cloning.models import CachedVoice
    async def run():
        c, p, library, assets = fixture(tmp_path, limit=1)
        sample = library.get_sample(assets[0].id)
        p.remote['legacy'] = RemoteVoice('legacy', f'Local clone {sample.sha256[:12]}',
            'Created by the local voice-cloning app.' if managed else 'User-owned voice', True, 'cloned', False, False)
        c.cache.set_cached(sample.sha256, CachedVoice('legacy', sample.filename, '', False), p.resolve_key(None).cache_namespace)
        await generate(c, p, library, assets[0])
        if managed:
            await generate(c, p, library, assets[1])
            assert p.deleted == ['legacy']
        else:
            with pytest.raises(ProviderError) as error:
                await generate(c, p, library, assets[1])
            assert error.value.code == 'voice_capacity_blocked'
            assert not p.deleted
        c.close()
    asyncio.run(run())


def test_expired_remix_validation_precedes_any_eviction(tmp_path):
    from voice_cloning.elevenlabs_remix import ElevenLabsRemix, RemixCandidate, account_fingerprint
    async def run():
        c, p, library, assets = fixture(tmp_path, limit=1)
        await generate(c, p, library, assets[0])
        p.remix = ElevenLabsRemix(p.settings, clock=lambda: 100)
        context = p.resolve_key(None)
        candidate = RemixCandidate('candidate', b'audio', 'audio/mpeg', 1, account_fingerprint(context), 99)
        with pytest.raises(ProviderError) as error:
            await c.promote(p, candidate, 'Remix', 'A prompt', context)
        assert error.value.status_code == 410
        assert not p.deleted and p.operations == 1
        c.close()
    asyncio.run(run())


def test_two_keys_for_one_account_share_queue_and_cloud_clone(tmp_path):
    async def run():
        c, p, library, assets = fixture(tmp_path)
        async with c.operation(p, 'key-one'):
            await c.synthesize(p, library.get_sample(assets[0].id), 'Hello', {}, p.default_model_id, 'key-one')
            queued = asyncio.create_task(c.synthesize(p, library.get_sample(assets[0].id), 'Hello', {}, p.default_model_id, 'key-two'))
            for _ in range(3):
                await asyncio.sleep(0)
            assert not queued.done()
        await queued
        assert p.operations == 1
        c.close()
    asyncio.run(run())


def test_rejected_upload_does_not_block_existing_voices_or_retry(tmp_path):
    async def run():
        c, p, library, assets = fixture(tmp_path)
        await generate(c, p, library, assets[0])
        original = p.create_voice
        async def rejected(*args, **kwargs):
            raise ProviderError('Invalid sample', 422, code='provider_request_rejected')
        p.create_voice = rejected
        with pytest.raises(ProviderError) as error:
            await generate(c, p, library, assets[1])
        assert error.value.code == 'provider_request_rejected'
        assert c.store.account('account').pending is None
        await generate(c, p, library, assets[0])
        p.create_voice = original
        await generate(c, p, library, assets[1])
        assert p.operations == 2
        c.close()
    asyncio.run(run())


def test_remix_promotion_does_not_require_instant_cloning_entitlement(tmp_path):
    from voice_cloning.elevenlabs_remix import ElevenLabsRemix, RemixCandidate, account_fingerprint
    from voice_cloning.voice_recipes import ProviderBinding
    async def run():
        c, p, library, assets = fixture(tmp_path)
        subscription = p.get_subscription
        async def no_cloning(*args, **kwargs):
            return replace(await subscription(*args, **kwargs), can_use_instant_voice_cloning=False)
        p.get_subscription = no_cloning
        context = p.resolve_key(None)
        remix = ElevenLabsRemix(p.settings, clock=lambda: 100)
        async def promoted(*args, **kwargs):
            return ProviderBinding(voice_id='remix', account_fingerprint=account_fingerprint(context))
        remix.promote = promoted
        p.remix = remix
        candidate = RemixCandidate('candidate', b'audio', 'audio/mpeg', 1, account_fingerprint(context), 200)
        binding = await c.promote(p, candidate, 'Remix', 'A prompt', context)
        assert binding.voice_id == 'remix'
        with pytest.raises(ProviderError) as error:
            await generate(c, p, library, assets[0])
        assert error.value.code == 'provider_permission'
        assert not p.deleted and not p.operations
        c.close()
    asyncio.run(run())


@pytest.mark.parametrize('operation', ['create', 'promotion'])
def test_definitive_rejection_releases_only_its_operation_reservation(tmp_path, operation):
    from voice_cloning.elevenlabs_remix import ElevenLabsRemix, RemixCandidate, account_fingerprint
    from voice_cloning.voice_recipes import ProviderBinding
    async def run():
        c, p, library, assets = fixture(tmp_path)
        subscription = p.get_subscription
        async def limited(*args, **kwargs):
            return replace(await subscription(*args, **kwargs), max_voice_add_edits=2)
        p.get_subscription = limited
        async def rejected(*args, **kwargs):
            raise ProviderError('Invalid input', 422, code='provider_request_rejected')
        if operation == 'create':
            successful = p.create_voice
            p.create_voice = rejected
            async def attempt():
                return await generate(c, p, library, assets[0])
        else:
            context = p.resolve_key(None)
            remix = ElevenLabsRemix(p.settings, clock=lambda: 100)
            remix.promote = rejected
            p.remix = remix
            candidate = RemixCandidate('candidate', b'audio', 'audio/mpeg', 1, account_fingerprint(context), 200)
            async def successful(*args, **kwargs):
                return ProviderBinding(voice_id='promoted', account_fingerprint=account_fingerprint(context))
            async def attempt():
                return await c.promote(p, candidate, 'Remix', 'A prompt', context)
        for _ in range(3):
            with pytest.raises(ProviderError) as error:
                await attempt()
            assert error.value.code == 'provider_request_rejected'
            assert c.store.account('account').operation_floor == 0
        c.close()
        c = CloudVoiceCoordinator(p.settings, library, c.cache)
        assert c.store.account('account').operation_floor == 0
        if operation == 'create':
            p.create_voice = successful
        else:
            p.remix.promote = successful
        await attempt()
        assert c.store.account('account').operation_floor == 1
        c.close()
    asyncio.run(run())


@pytest.mark.parametrize("operation", ["create", "delete", "promotion"])
@pytest.mark.parametrize("ambiguous", [False, True])
def test_cancelled_mutation_persists_definitive_failure_before_releasing_account(tmp_path, operation, ambiguous):
    from voice_cloning.elevenlabs_remix import ElevenLabsRemix, RemixCandidate, account_fingerprint

    async def run():
        c, p, library, assets = fixture(tmp_path, limit=1 if operation == "delete" else 2)
        await generate(c, p, library, assets[0])
        entered, release = asyncio.Event(), asyncio.Event()

        async def rejected(*args, **kwargs):
            entered.set()
            await release.wait()
            raise ProviderError("Rejected mutation", 503 if ambiguous else 422)

        if operation == "promotion":
            context = p.resolve_key(None)
            p.remix = ElevenLabsRemix(p.settings, clock=lambda: 100)
            p.remix.promote = rejected
            candidate = RemixCandidate("candidate", b"audio", "audio/mpeg", 1, account_fingerprint(context), 200)
            request = c.promote(p, candidate, "Remix", "A prompt", context)
        else:
            setattr(p, "delete_voice" if operation == "delete" else "create_voice", rejected)
            request = generate(c, p, library, assets[1])

        task = asyncio.create_task(request)
        await entered.wait()
        task.cancel()
        await asyncio.sleep(0)
        task.cancel()
        await asyncio.sleep(0)
        assert not task.done()
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await task

        account = c.store.account("account")
        assert bool(account.pending) == ambiguous
        assert account.operation_floor == (2 if ambiguous and operation != "delete" else 1)
        c.close()
        c = CloudVoiceCoordinator(p.settings, library, c.cache)
        assert bool(c.store.account("account").pending) == ambiguous
        if ambiguous:
            with pytest.raises(ProviderError) as error:
                await generate(c, p, library, assets[0])
            assert error.value.code == "voice_mutation_uncertain"
        else:
            await generate(c, p, library, assets[0])
        assert not p.deleted and p.operations == 1
        c.close()

    asyncio.run(run())
