"""Shared identity routing for auditions and saved recipe speech."""
from dataclasses import dataclass
from datetime import UTC, datetime

from ..cache import VoiceCache
from ..config import Settings
from ..elevenlabs_remix import verify_binding
from ..models import VoiceSample
from ..providers import ProviderRegistry
from ..voice_lab_client import VoiceLabClient, VoiceLabError
from ..voice_library import VoiceLibraryProtocol
from ..voice_recipes import VoiceDefinition


@dataclass(frozen=True)
class RecipeRender:
    audio: bytes
    content_type: str
    engine: str
    model_id: str
    provider_voice_id: str
    character_count: int | None
    request_id: str | None


class RecipeRenderer:
    def __init__(self, settings: Settings, library: VoiceLibraryProtocol, cache: VoiceCache,
                 registry: ProviderRegistry, native: VoiceLabClient, rotation=None):
        self.settings, self.library, self.cache, self.registry, self.native = settings, library, cache, registry, native
        self.rotation = rotation

    def sources(self, definition: VoiceDefinition) -> list[VoiceSample]:
        samples = []
        for source in definition.sources:
            sample = self.library.get_sample(source.voice_id)
            if sample.sha256 != source.sha256:
                raise VoiceLabError("A recipe source changed. Create a fresh Voice Lab voice.", 409)
            samples.append(sample)
        return samples

    async def provider_voice(self, definition: VoiceDefinition, provider_key):
        provider = self.registry.get("elevenlabs")
        context = provider.resolve_key(provider_key)
        if definition.provider_binding:
            verify_binding(definition.provider_binding, context)
            return provider, context, definition.provider_binding.voice_id
        sample = self.sources(definition)[0]
        if self.rotation and hasattr(provider, "management"):
            cached, _ = await self.rotation.acquire(self.rotation.current.get(), sample)
            return provider, context, cached.voice_id
        cached = self.cache.get(sample.sha256, namespace=context.cache_namespace)
        if cached is None:
            clone = await provider.create_voice(sample, api_key=context.api_key)
            cached = self.cache.set(sample, clone, namespace=context.cache_namespace)
        if cached.requires_verification:
            raise VoiceLabError("Complete provider voice verification before using this voice.", 409)
        return provider, context, cached.voice_id

    async def render(self, definition: VoiceDefinition, text: str, provider_key=None, voice_settings=None,
                     *, apply_acoustics=True) -> RecipeRender:
        if definition.engine == "elevenlabs" and self.rotation:
            async with self.rotation.operation(self.registry.get("elevenlabs"), provider_key):
                return await self._render(definition, text, provider_key, voice_settings, apply_acoustics=apply_acoustics)
        return await self._render(definition, text, provider_key, voice_settings, apply_acoustics=apply_acoustics)

    async def _render(self, definition, text, provider_key, voice_settings, *, apply_acoustics):
        sources = self.sources(definition)
        if definition.engine == "qwen-mlx":
            if voice_settings:
                raise VoiceLabError("Provider tuning does not apply to local Qwen voices. Edit the voice in Voice Lab.", 422)
            audio = await self.native.synthesize(text, sources, weight_b=definition.weight_b, revision=definition.model_revision)
            result = RecipeRender(audio, "audio/wav", "qwen-mlx", definition.model_id, "", len(text), None)
        else:
            provider, context, voice_id = await self.provider_voice(definition, provider_key)
            settings = provider.normalize_voice_settings(voice_settings)
            if self.rotation and hasattr(provider, "management") and not definition.provider_binding:
                speech, cached, _ = await self.rotation.synthesize(provider, sources[0], text, settings, definition.model_id, provider_key)
                voice_id = cached.voice_id
            elif self.rotation:
                speech = await self.rotation._settle(provider.create_speech(voice_id, text, settings, definition.model_id, api_key=context.api_key))
            else:
                speech = await provider.create_speech(voice_id, text, settings, definition.model_id, api_key=context.api_key)
            result = RecipeRender(speech.audio, "audio/mpeg", "elevenlabs", definition.model_id, voice_id, speech.character_count, speech.request_id)
        if apply_acoustics and not definition.acoustics.bypass:
            from dataclasses import replace
            audio = await self.native.process(result.audio, definition.acoustics)
            result = replace(result, audio=audio, content_type="audio/wav")
        return result
