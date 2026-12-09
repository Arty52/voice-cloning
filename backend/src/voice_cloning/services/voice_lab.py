"""Voice Lab orchestration: immutable inputs, explicit previews, and recipe saves."""
import asyncio
from contextlib import nullcontext
from datetime import UTC, datetime
import hashlib
import json
import time
from uuid import uuid4

from ..elevenlabs_remix import RemixCandidate, account_fingerprint
from ..models import VoiceSample
from ..providers import ProviderError
from ..samples import slugify_voice_name
from ..voice_lab_client import VoiceLabError
from ..voice_recipes import AcousticSettings, ProviderBinding, RecipeSource, VoiceDefinition
from .recipe_rendering import RecipeRenderer
from .voice_lab_contracts import LOCAL_MODEL_ID, LOCAL_MODEL_REVISION, PreviewRequest, SaveRecipeRequest
from .voice_lab_store import VoiceLabStore


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


class VoiceLabService:
    def __init__(self, renderer: RecipeRenderer):
        self.renderer = renderer
        self.store = VoiceLabStore(renderer.settings.storage_dir / "voice-lab" / "previews")
        self.tasks, self.locks = {}, {}

    async def capabilities(self, provider_key=None):
        try:
            local = await self.renderer.native.capabilities()
        except VoiceLabError as exc:
            local = {"ready": False, "unavailableReason": exc.detail, "dspReady": False}
        try:
            provider = self.renderer.registry.get("elevenlabs")
            provider.resolve_key(provider_key)
            remix = {"available": hasattr(provider, "remix"), "unavailableReason": None}
        except (ProviderError, RuntimeError):
            remix = {"available": False, "unavailableReason": "Configure an ElevenLabs key for provider shaping and remixing."}
        return {"local": {"ready": bool(local.get("ready")), "unavailableReason": local.get("unavailableReason"),
                          "modelId": LOCAL_MODEL_ID, "modelRevision": LOCAL_MODEL_REVISION},
                "dspReady": bool(local.get("dspReady")), "remix": remix}

    def definition(self, request: PreviewRequest):
        library = self.renderer.library
        asset = library.get_asset(request.source_voice_id)
        if asset.voice_definition:
            if request.mode == "blend":
                raise VoiceLabError("Blend original library voices. Shape a saved blend to adjust it further.", 422)
            if request.engine != asset.voice_definition.engine:
                raise VoiceLabError("Saved voices keep their synthesis engine.", 422)
            return asset.voice_definition.model_copy(update={"acoustics": AcousticSettings()})
        sources = [asset]
        if request.mode == "blend":
            second = library.get_asset(request.second_voice_id)
            if second.voice_definition:
                raise VoiceLabError("Choose an original library voice as the second source.", 422)
            sources.append(second)
        return VoiceDefinition(kind="blend" if request.mode == "blend" else "shape", engine=request.engine,
            model_id=LOCAL_MODEL_ID if request.engine == "qwen-mlx" else (request.model_id or self.renderer.registry.get("elevenlabs").default_model_id),
            model_revision=LOCAL_MODEL_REVISION if request.engine == "qwen-mlx" else "provider-managed",
            sources=tuple(RecipeSource(voice_id=source.id, sha256=library.get_sample(source.id).sha256) for source in sources),
            weight_b=request.weight_b if request.mode == "blend" else 0)

    async def start(self, request: PreviewRequest, provider_key=None):
        definition = self.definition(request)
        self.renderer.sources(definition)
        context = None
        if definition.engine == "elevenlabs":
            context = self.renderer.registry.get("elevenlabs").resolve_key(provider_key)
        if request.mode == "remix" and not hasattr(self.renderer.registry.get("elevenlabs"), "remix"):
            raise VoiceLabError("This provider does not support voice remixing.", 422)
        self.store.reserve_capacity()
        self.locks = {key: lock for key, lock in self.locks.items() if key in self.store.jobs}
        identity = {"request": request.model_dump(mode="json", by_alias=True), "definition": definition.payload()}
        job = {"id": uuid4().hex, "status": "pending", "createdAt": datetime.now(UTC).isoformat(),
               **identity, "fingerprint": fingerprint(identity), "candidates": [], "error": None,
               "accountFingerprint": account_fingerprint(context) if context else None, "saves": {}}
        self.store.save(job)
        self.tasks[job["id"]] = asyncio.create_task(self._render(job, request, definition, provider_key))
        return self.payload(job)

    async def _render(self, job, request, definition, provider_key):
        try:
            job["status"] = "running"
            self.store.save(job)
            rotation = self.renderer.rotation
            scope = rotation.operation(self.renderer.registry.get("elevenlabs"), provider_key) if rotation and definition.engine == "elevenlabs" else nullcontext()
            async with scope:
                if request.mode == "remix":
                    provider, context, voice_id = await self.renderer.provider_voice(definition, provider_key)
                    preview = provider.remix.previews(voice_id, request.prompt, request.text, request.strength, context)
                    candidates = await rotation._settle(preview) if rotation else await preview
                    if rotation and not definition.provider_binding:
                        execution = rotation.current.get()
                        resource = rotation._account(execution).voices[definition.sources[0].sha256]
                        resource.record_use(execution.run_id, datetime.now(UTC))
                        rotation.store.save()
                    for candidate in candidates:
                        self._candidate(job, candidate.audio, candidate.content_type, {
                            "generatedVoiceId": candidate.generated_voice_id, "expiresAt": candidate.expires_at,
                            "durationSeconds": candidate.duration_seconds})
                else:
                    result = await self.renderer.render(definition, request.text, provider_key, apply_acoustics=False)
                    self._candidate(job, result.audio, result.content_type)
            job["status"] = "success"
        except asyncio.CancelledError:
            job.update(status="canceled", error="Voice preview was canceled.")
        except (VoiceLabError, ProviderError) as exc:
            job.update(status="error", error=str(exc), errorCode=getattr(exc, "code", None))
        except Exception:
            job.update(status="error", error="Voice preview failed. Check the selected sources and engine.")
        finally:
            self.store.save(job)
            self.tasks.pop(job["id"], None)

    def _candidate(self, job, audio, content_type, metadata=None):
        candidate_id = uuid4().hex
        filename = candidate_id + (".wav" if content_type == "audio/wav" else ".mp3")
        self.store.path(job["id"], filename).write_bytes(audio)
        job["candidates"].append({"id": candidate_id, "filename": filename, "contentType": content_type,
            "sha256": hashlib.sha256(audio).hexdigest(), **(metadata or {})})

    def authorized_job(self, job_id, provider_key=None):
        job = self.store.get(job_id)
        if job.get("accountFingerprint"):
            context = self.renderer.registry.get("elevenlabs").resolve_key(provider_key)
            if account_fingerprint(context) != job["accountFingerprint"]:
                raise VoiceLabError("This preview belongs to a different ElevenLabs key or account.", 409)
        return job

    def payload(self, job):
        return {key: job[key] for key in ("id", "status", "createdAt", "fingerprint", "request", "error")} | {
            "definition": job["definition"], "candidates": [{key: candidate[key] for key in ("id", "contentType")} |
                {"audioUrl": f"/api/voice-lab/previews/{job['id']}/candidates/{candidate['id']}/audio",
                 "expiresAt": candidate.get("expiresAt")} for candidate in job["candidates"]], "errorCode": job.get("errorCode")}

    def candidate(self, job, candidate_id):
        candidate = next((item for item in job["candidates"] if item["id"] == candidate_id), None)
        if candidate is None:
            raise VoiceLabError("Preview candidate was not found.", 404)
        return candidate

    def audio(self, job_id, candidate_id, provider_key=None):
        job = self.authorized_job(job_id, provider_key)
        candidate = self.candidate(job, candidate_id)
        try:
            audio = self.store.path(job_id, candidate["filename"]).read_bytes()
        except OSError as exc:
            raise VoiceLabError("Preview audio is no longer available. Render a fresh preview.", 410) from exc
        if hashlib.sha256(audio).hexdigest() != candidate["sha256"]:
            raise VoiceLabError("Preview audio changed. Render a fresh preview.", 409)
        return audio, candidate["contentType"]

    async def save(self, job_id, request: SaveRecipeRequest, provider_key=None):
        self.authorized_job(job_id, provider_key)
        async with self.locks.setdefault(job_id, asyncio.Lock()):
            job = self.authorized_job(job_id, provider_key)
            if job["status"] != "success" or job["fingerprint"] != request.expected_fingerprint:
                raise VoiceLabError("This preview is stale or incomplete. Render a fresh preview.", 409)
            definition = VoiceDefinition.model_validate(job["definition"])
            self.renderer.sources(definition)
            candidate = self.candidate(job, request.candidate_id)
            audio, content_type = self.audio(job_id, candidate["id"], provider_key)
            save_key = fingerprint(request.model_dump(mode="json"))
            if save_key in job["saves"]:
                return self.renderer.library.get_asset(job["saves"][save_key])
            if not request.name.strip():
                raise VoiceLabError("Voice name is required.", 422)
            prior = job.get("saveAttempt") or {}
            existing = next((v for v in self.renderer.library.list_assets() if v.id == slugify_voice_name(request.name)), None)
            if existing and prior.get("key") != save_key:
                raise VoiceLabError("A voice with that name already exists.", 409)
            if not existing:
                self.renderer.library.validate_prepared_upload(request.name, "preview.wav")
            job["saving"] = True
            try:
                processed = await self.renderer.native.process(audio, request.acoustics)
                if job["request"]["mode"] == "remix":
                    definition = await self._promote(job, candidate, definition, request.name, audio, provider_key)
                definition = VoiceDefinition.model_validate({**definition.payload(), "acoustics": request.acoustics.model_dump(by_alias=True)})
                audio = processed
                if not request.acoustics.bypass:
                    content_type = "audio/wav"
                sample = VoiceSample(audio, "preview.wav" if content_type == "audio/wav" else "preview.mp3", content_type, hashlib.sha256(audio).hexdigest())
                # Retry recovery after a successful library write but a lost receipt.
                if existing and prior.get("key") == save_key and existing.voice_definition == definition and existing.sha256 == prior.get("sha256"):
                    asset = existing
                else:
                    job["saveAttempt"] = {"key": save_key, "sha256": sample.sha256}
                    self.store.save(job)
                    asset = self.renderer.library.add_processed_sample(request.name, sample, (), voice_definition=definition)
                job["saves"][save_key] = asset.id
                self.store.save(job)
                return asset
            finally:
                job["saving"] = False
                self.store.save(job)

    async def _promote(self, job, candidate, definition, name, audio, provider_key):
        provider = self.renderer.registry.get("elevenlabs")
        context = provider.resolve_key(provider_key)
        if not candidate.get("binding"):
            if job.get("promotionUncertain") and not self.renderer.rotation:
                raise VoiceLabError("Provider promotion could not be confirmed. Check your ElevenLabs voices before generating a new remix.", 409)
            job["promotionPending"] = True
            self.store.save(job)
            try:
                preview = RemixCandidate(candidate["generatedVoiceId"], audio, candidate["contentType"],
                    candidate["durationSeconds"], job["accountFingerprint"], candidate["expiresAt"])
                binding = await self.renderer.rotation.promote(provider, preview, name, job["request"]["prompt"], context) if self.renderer.rotation else await provider.remix.promote(preview, name, job["request"]["prompt"], context)
                candidate["binding"] = binding.model_dump(mode="json", by_alias=True)
                self.store.save(job)
            except ProviderError as exc:
                job["promotionUncertain"] = exc.status_code in {502, 503, 504}
                raise
            except BaseException:
                job["promotionUncertain"] = True
                raise
            finally:
                job["promotionPending"] = False
                self.store.save(job)
        return VoiceDefinition.model_validate({**definition.payload(), "kind": "remix",
            "providerBinding": candidate["binding"], "remixPrompt": job["request"]["prompt"]})

    async def delete(self, job_id, provider_key=None):
        self.authorized_job(job_id, provider_key)
        async with self.locks.setdefault(job_id, asyncio.Lock()):
            task = self.tasks.get(job_id)
            if task:
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
            self.store.delete(job_id)
            self.tasks.pop(job_id, None)
        self.locks.pop(job_id, None)

    async def close(self):
        tasks = tuple(self.tasks.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
