from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Mapping

from ..cache import VoiceCache
from ..config import Settings
from ..models import CachedVoice, VoiceSample
from ..providers import ProviderError, ProviderKeyContext, VoiceProvider
from ..voice_library import VoiceLibrary
from .cancellation import await_or_cancel_on_disconnect
from .recipe_rendering import RecipeRenderer
from ..voice_lab_client import VoiceLabError
from ..voice_recipes import VoiceDefinition


@dataclass(frozen=True)
class SpeechGeneration:
    audio: bytes
    sample: VoiceSample
    cached_voice: CachedVoice
    cache_state: str
    app_voice_id: str
    model_id: str
    character_count: int | None
    request_id: str | None
    content_type: str = "audio/mpeg"
    provider_id: str | None = None
    voice_definition: VoiceDefinition | None = None


class SpeechServiceError(Exception):
    def __init__(self, detail: str, status_code: int, code: str | None = None) -> None:
        super().__init__(detail)
        self.detail = detail
        self.status_code = status_code
        self.code = code


async def generate_speech(
    *,
    text: str,
    voice_id: str | None,
    model_id: str | None,
    voice_settings: Mapping[str, Any] | None,
    settings: Settings,
    provider: VoiceProvider,
    voice_cache: VoiceCache,
    voice_library: VoiceLibrary,
    is_disconnected: Callable[[], Awaitable[bool]],
    provider_key: str | None = None,
    recipe_renderer: RecipeRenderer | None = None,
) -> SpeechGeneration:
    normalized_text = text.strip()
    if not normalized_text:
        raise SpeechServiceError("Text is required.", 422)
    if len(normalized_text) > settings.max_text_chars:
        raise SpeechServiceError(f"Text must be {settings.max_text_chars} characters or fewer.", 422)

    app_voice_id = (voice_id or voice_library.default_voice_id()).strip()
    if not app_voice_id:
        raise SpeechServiceError("Add or select a voice before generating speech.", 422)

    asset = voice_library.get_asset(app_voice_id)
    if asset.voice_definition:
        if recipe_renderer is None:
            raise SpeechServiceError("Voice Lab generation is not configured.", 503)
        try:
            rendered = await await_or_cancel_on_disconnect(is_disconnected, lambda: recipe_renderer.render(
                asset.voice_definition, normalized_text, provider_key, voice_settings))
        except (VoiceLabError, ProviderError, RuntimeError) as exc:
            raise SpeechServiceError(str(exc), getattr(exc, "status_code", 503), getattr(exc, "code", None)) from exc
        return SpeechGeneration(
            audio=rendered.audio,
            sample=VoiceSample(b"", asset.file_path, asset.content_type, asset.sha256),
            cached_voice=CachedVoice(rendered.provider_voice_id or asset.id, asset.name, asset.created_at, False),
            cache_state="recipe", app_voice_id=asset.id, model_id=rendered.model_id,
            character_count=rendered.character_count, request_id=rendered.request_id,
            content_type=rendered.content_type, provider_id=rendered.engine, voice_definition=asset.voice_definition)

    try:
        key_context = provider.resolve_key(provider_key)
        normalized_voice_settings = provider.normalize_voice_settings(voice_settings)
    except (RuntimeError, ProviderError) as exc:
        status_code = exc.status_code if isinstance(exc, ProviderError) else 500
        raise SpeechServiceError(str(exc), status_code) from exc

    sample = voice_library.get_sample(app_voice_id)

    selected_model_id = model_id.strip() if model_id and model_id.strip() else provider.default_model_id
    rotation = getattr(recipe_renderer, "rotation", None)
    if rotation and hasattr(provider, "management"):
        try:
            speech, cached_voice, cache_state = await await_or_cancel_on_disconnect(
                is_disconnected,
                lambda: rotation.synthesize(provider, sample, normalized_text, normalized_voice_settings, selected_model_id, provider_key),
            )
        except ProviderError as exc:
            raise SpeechServiceError(str(exc), exc.status_code, exc.code) from exc
    else:
        cached_voice = voice_cache.get(sample.sha256, namespace=key_context.cache_namespace)
        cache_state = "hit"
        if cached_voice is None:
            cached_voice = _migrate_legacy_server_cache_entry(voice_cache, sample, key_context)
        if cached_voice is None:
            cache_state = "miss"
            try:
                clone = await await_or_cancel_on_disconnect(
                    is_disconnected,
                    lambda: provider.create_voice(sample, api_key=key_context.api_key),
                )
            except ProviderError as exc:
                raise SpeechServiceError(str(exc), exc.status_code, exc.code) from exc
            cached_voice = voice_cache.set(sample, clone, namespace=key_context.cache_namespace)
    
        try:
            speech = await await_or_cancel_on_disconnect(
                is_disconnected,
                lambda: provider.create_speech(
                    cached_voice.voice_id,
                    normalized_text,
                    normalized_voice_settings,
                    selected_model_id,
                    api_key=key_context.api_key,
                ),
            )
        except ProviderError as exc:
            raise SpeechServiceError(str(exc), exc.status_code, exc.code) from exc

    return SpeechGeneration(
        audio=speech.audio,
        sample=sample,
        cached_voice=cached_voice,
        cache_state=cache_state,
        app_voice_id=app_voice_id,
        model_id=selected_model_id,
        character_count=speech.character_count,
        request_id=speech.request_id,
        provider_id=provider.id,
    )


def _migrate_legacy_server_cache_entry(
    voice_cache: VoiceCache,
    sample: VoiceSample,
    key_context: ProviderKeyContext,
) -> CachedVoice | None:
    if key_context.source != "server":
        return None
    legacy_voice = voice_cache.get(sample.sha256)
    if legacy_voice is None:
        return None
    return voice_cache.set_cached(sample.sha256, legacy_voice, namespace=key_context.cache_namespace)
