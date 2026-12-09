"""Account coordination and safe, source-backed ElevenLabs voice rotation."""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import uuid4

from ..models import CachedVoice
from ..providers import ProviderError
from .cloud_voice_policy import eviction_order
from .cloud_voice_store import CloudVoice, CloudVoiceStore, PendingMutation, RegistryError


@dataclass
class Execution:
    account_id: str
    provider: object
    context: object
    run_id: str


class CloudVoiceCoordinator:
    def __init__(self, settings, library, cache):
        self.library, self.cache = library, cache
        self.store = CloudVoiceStore(settings.storage_dir / "cloud-voices.json")
        self.locks = {}
        self.active = set()
        self.current = ContextVar("cloud_voice_execution", default=None)

    @asynccontextmanager
    async def operation(self, provider, key=None, *, run_id=None, on_wait=None):
        if not hasattr(provider, "management"):
            yield None
            return
        existing = self.current.get()
        context = provider.resolve_key(key)
        if existing is not None and existing.context.cache_namespace == context.cache_namespace:
            yield existing
            return
        account_id = await provider.management.account_id(context.api_key)
        try:
            self.store.claim()
            self.store.import_cache(self.cache.cache_path)
            if on_wait:
                on_wait("waiting_for_account")
            async with self.locks.setdefault(account_id, asyncio.Lock()):
                execution = Execution(account_id, provider, context, run_id or uuid4().hex)
                token = self.current.set(execution)
                try:
                    if on_wait:
                        on_wait("preparing_voice")
                    await self._reconcile(execution)
                    yield execution
                finally:
                    self.current.reset(token)
        except RegistryError as exc:
            raise ProviderError(str(exc), 503, code="voice_registry_unavailable") from exc

    def close(self):
        self.store.close()

    def _account(self, execution):
        return self.store.account(execution.account_id)

    def resources(self):
        samples, retention, protected = {}, {}, set()
        priorities = {"normal": 0, "prefer": 1, "never": 2}
        for asset in self.library.list_assets():
            definition = asset.voice_definition
            if definition and definition.provider_binding:
                protected.add(definition.provider_binding.voice_id)
                continue
            if definition and definition.engine != "elevenlabs":
                continue
            source_id = definition.sources[0].voice_id if definition else asset.id
            fingerprint = definition.sources[0].sha256 if definition else asset.sha256
            policy = asset.cloud_retention if asset.cloud_retention in priorities else "never"
            if priorities[policy] > priorities.get(retention.get(fingerprint), -1):
                retention[fingerprint] = policy
            try:
                sample = self.library.get_sample(source_id)
                if sample.sha256 == fingerprint:
                    samples[fingerprint] = sample
            except Exception:
                # Missing/changed sources cannot authorize deletion of a cloud clone.
                continue
        return samples, retention, protected

    async def _adopt(self, execution, sample):
        account = self._account(execution)
        resource = account.voices.setdefault(sample.sha256, CloudVoice(sample_hash=sample.sha256))
        if resource.voice_id:
            return resource
        namespaces = [execution.context.cache_namespace]
        if execution.context.source == "server":
            namespaces.append("default")
        for namespace in namespaces:
            entry = self.store.state.candidates.get(namespace, {}).get(sample.sha256)
            if not entry:
                continue
            remote = await execution.provider.management.get_voice(entry["voice_id"], execution.context.api_key)
            if remote is None:
                continue
            resource.voice_id = remote.voice_id
            resource.created_at = str(entry.get("created_at") or "")
            resource.requires_verification = remote.requires_verification is True or bool(entry.get("requires_verification"))
            resource.managed = (remote.owned and remote.category == "cloned" and not remote.shared
                and remote.name == f"Local clone {sample.sha256[:12]}"
                and remote.description == "Created by the local voice-cloning app.")
            self.store.save()
            return resource
        return resource

    async def _reconcile(self, execution):
        account = self._account(execution)
        pending = account.pending
        if pending is None:
            return
        management, key = execution.provider.management, execution.context.api_key
        if pending.kind == "delete":
            remote = await management.get_voice(pending.voice_id, key)
            if remote is not None:
                raise self._uncertain()
            resource = account.voices.get(pending.sample_hash)
            if resource:
                resource.voice_id = None
        else:
            matches = [v for v in await management.list_voices(key) if v.description == pending.marker and v.owned]
            if len(matches) != 1:
                raise self._uncertain()
            remote = matches[0]
            if pending.kind == "promotion":
                account.promotions[pending.sample_hash] = remote.voice_id
            else:
                resource = account.voices.setdefault(pending.sample_hash, CloudVoice(sample_hash=pending.sample_hash))
                resource.voice_id, resource.managed, resource.marker = remote.voice_id, True, pending.marker
                resource.requires_verification = remote.requires_verification is not False
                resource.created_at = datetime.now(UTC).isoformat()
        account.pending = None
        self.store.save()

    @staticmethod
    def _uncertain():
        return ProviderError("A cloud voice operation could not be confirmed. Check ElevenLabs and retry after reconciliation; no further voices will be removed.", 409, code="voice_mutation_uncertain")

    async def _settle(self, awaitable, *, mutation_account=None):
        # Keep the account and voice lease until the provider call finishes, even
        # when the client disconnects. A lost response stays in the durable journal.
        task = asyncio.create_task(awaitable)
        try:
            return await asyncio.shield(task)
        except asyncio.CancelledError:
            while not task.done():
                try:
                    await asyncio.shield(task)
                except asyncio.CancelledError:
                    continue  # Repeated cancellation must not cancel the provider call.
                except Exception:
                    break
            if not task.cancelled():
                error = task.exception()
                if mutation_account is not None and isinstance(error, ProviderError) and error.status_code < 500:
                    self._release_rejected_mutation(mutation_account)
            raise

    async def _capacity(self, execution, *, instant_clone=True):
        account = self._account(execution)
        summary = await execution.provider.get_subscription(api_key=execution.context.api_key)
        values = (summary.voice_slots_used, summary.voice_limit, summary.voice_add_edit_counter, summary.max_voice_add_edits)
        if any(type(value) is not int or value < 0 for value in values):
            raise ProviderError("Voice slot or operation limits are unavailable. Existing cloud voices can still be used.", 409, code="voice_metadata_unavailable")
        if instant_clone and summary.can_use_instant_voice_cloning is not True:
            raise ProviderError("This account cannot create instant voice clones.", 403, code="provider_permission")
        if account.operation_reset != summary.next_character_count_reset_unix:
            account.operation_floor = summary.voice_add_edit_counter
            account.operation_reset = summary.next_character_count_reset_unix
        account.operation_floor = max(account.operation_floor, summary.voice_add_edit_counter)
        if account.operation_floor >= summary.max_voice_add_edits:
            raise ProviderError("ElevenLabs voice-operation allowance is exhausted. Resume after the allowance resets.", 409, code="voice_operations_exhausted")
        if summary.voice_slots_used >= summary.voice_limit:
            await self._evict(execution)
            refreshed = await execution.provider.get_subscription(api_key=execution.context.api_key)
            if refreshed.voice_slots_used is None or refreshed.voice_limit is None or refreshed.voice_slots_used >= refreshed.voice_limit:
                raise ProviderError("ElevenLabs has not confirmed a free voice slot. Retry later.", 409, code="voice_capacity_blocked")
        account.operation_floor += 1
        self.store.save()

    async def _evict(self, execution):
        account = self._account(execution)
        samples, retention, protected = self.resources()
        for sample in samples.values():
            await self._adopt(execution, sample)
        candidates = [v for v in account.voices.values() if v.managed and v.voice_id and v.sample_hash in samples
                      and not v.requires_verification and v.voice_id not in protected and v.voice_id not in self.active]
        for resource in eviction_order(candidates, retention):
            remote = await execution.provider.management.get_voice(resource.voice_id, execution.context.api_key)
            if remote is None:
                resource.voice_id = None
                self.store.save()
                continue
            owned = remote.owned and remote.category == "cloned" and not remote.shared and remote.requires_verification is False
            marker_matches = remote.description == resource.marker if resource.marker else (remote.description == "Created by the local voice-cloning app." and remote.name == f"Local clone {resource.sample_hash[:12]}")
            samples, latest, protected = self.resources()
            if not owned or not marker_matches or latest.get(resource.sample_hash) not in {"normal", "prefer"} or resource.sample_hash not in samples or resource.voice_id in protected:
                continue
            account.pending = PendingMutation(kind="delete", sample_hash=resource.sample_hash, voice_id=resource.voice_id)
            self.store.save()
            try:
                await self._settle(execution.provider.management.delete_voice(resource.voice_id, execution.context.api_key), mutation_account=account)
            except ProviderError as exc:
                self._mutation_failed(account, exc)
            await self._reconcile(execution)
            return
        names = [v.name for v in self.library.list_assets() if v.cloud_retention == "never"]
        suffix = " Never Rotate: " + ", ".join(names) + "." if names else ""
        raise ProviderError("No safely replaceable cloud clone is available. Change retention in Voice Library or free an ElevenLabs slot." + suffix, 409, code="voice_capacity_blocked")

    def _release_rejected_mutation(self, account):
        if account.pending and account.pending.kind in {"create", "promotion"}:
            account.operation_floor = max(0, account.operation_floor - 1)
        account.pending = None
        self.store.save()

    def _mutation_failed(self, account, exc):
        if exc.status_code < 500:
            self._release_rejected_mutation(account)
            raise exc
        raise self._uncertain() from exc

    async def acquire(self, execution, sample):
        account = self._account(execution)
        resource = await self._adopt(execution, sample)
        state = "hit"
        if resource.voice_id:
            remote = await execution.provider.management.get_voice(resource.voice_id, execution.context.api_key)
            if remote is None:
                resource.voice_id = None
            elif remote.requires_verification is not None:
                resource.requires_verification = remote.requires_verification
            self.store.save()
        if not resource.voice_id:
            state = "miss"
            await self._capacity(execution)
            marker = f"Voice Studio {self.store.state.installation_id} {uuid4().hex} {sample.sha256}"
            account.pending = PendingMutation(kind="create", sample_hash=sample.sha256, marker=marker)
            self.store.save()
            try:
                clone = await self._settle(execution.provider.create_voice(sample, api_key=execution.context.api_key, management_marker=marker), mutation_account=account)
            except ProviderError as exc:
                self._mutation_failed(account, exc)
            resource.voice_id, resource.managed, resource.marker = clone.voice_id, True, marker
            resource.requires_verification = clone.requires_verification
            resource.created_at = datetime.now(UTC).isoformat()
            account.pending = None
            self.store.save()
        if resource.requires_verification:
            raise ProviderError("Complete this voice's verification in ElevenLabs, then resume.", 409, code="voice_verification_required")
        cached = CachedVoice(resource.voice_id, sample.filename, resource.created_at, resource.requires_verification)
        self.cache.set_cached(sample.sha256, cached, execution.context.cache_namespace)
        return cached, state

    async def synthesize(self, provider, sample, text, settings, model, key=None):
        async with self.operation(provider, key) as execution:
            for attempt in range(2):
                cached, state = await self.acquire(execution, sample)
                self.active.add(cached.voice_id)
                try:
                    result = await self._settle(provider.create_speech(cached.voice_id, text, settings, model, api_key=execution.context.api_key))
                    resource = self._account(execution).voices[sample.sha256]
                    resource.record_use(execution.run_id, datetime.now(UTC))
                    self.store.save()
                    return result, cached, state
                except ProviderError as exc:
                    resource = self._account(execution).voices[sample.sha256]
                    if exc.code == "voice_verification_required":
                        resource.requires_verification = True
                        self.store.save()
                    if exc.code != "voice_not_found" or attempt:
                        raise
                    resource.voice_id = None
                    self.store.save()
                finally:
                    self.active.discard(cached.voice_id)

    async def promote(self, provider, candidate, name, prompt, context):
        from ..voice_recipes import ProviderBinding
        from ..elevenlabs_remix import verify_binding
        verify_binding(ProviderBinding(voice_id=candidate.generated_voice_id,
                                      account_fingerprint=candidate.account_fingerprint), context)
        async with self.operation(provider, context.api_key) as execution:
            account = self._account(execution)
            receipt = account.promotions.get(candidate.generated_voice_id)
            if receipt:
                return ProviderBinding(voice_id=receipt, account_fingerprint=candidate.account_fingerprint)
            provider.remix.validate_promotion(candidate, name, context)
            await self._capacity(execution, instant_clone=False)
            marker = f"Voice Studio remix {self.store.state.installation_id} {uuid4().hex}"
            account.pending = PendingMutation(kind="promotion", sample_hash=candidate.generated_voice_id, marker=marker)
            self.store.save()
            try:
                binding = await self._settle(provider.remix.promote(candidate, name, prompt, context, management_marker=marker), mutation_account=account)
            except ProviderError as exc:
                self._mutation_failed(account, exc)
            account.promotions[candidate.generated_voice_id] = binding.voice_id
            account.pending = None
            self.store.save()
            return binding
