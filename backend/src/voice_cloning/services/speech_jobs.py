from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
import re
import shutil
from typing import Any, Mapping
from uuid import uuid4

from ..cache import VoiceCache
from ..config import Settings
from ..models import SpeechJob, SpeechJobSegment, SpeechSegmentAssignmentKind
from ..persistence.database import SessionFactory, unit_of_work
from ..persistence.jobs import SqlAlchemySpeechGenerationJobRepository
from ..providers import VoiceProvider, ProviderError
from ..samples import sample_hash
from ..voice_library import VoiceLibrary
from .cancellation import cancel_and_drain_task
from .recipe_rendering import RecipeRenderer
from .speech import SpeechServiceError, generate_speech
from .speech_timing import validate_cue_windows
from .speech_schedule import grouped_segments, source_fingerprint
from .speech_revisions import SpeechSegmentReplacement, revision_segments
from .speech_audio import (
    SPEECH_RESULT_FILENAME,
    SpeechAudioProcessor,
    SpeechAudioProcessorError,
)


SEGMENTS_DIR_NAME = "segments"
SEGMENT_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")


class SpeechJobServiceError(Exception):
    def __init__(self, detail: str, status_code: int) -> None:
        super().__init__(detail)
        self.detail = detail
        self.status_code = status_code


class SpeechJobService:
    def __init__(
        self,
        settings: Settings,
        voice_cache: VoiceCache,
        voice_library: VoiceLibrary,
        audio_processor: SpeechAudioProcessor | None = None,
        job_session_factory: SessionFactory | None = None,
        recipe_renderer: RecipeRenderer | None = None,
    ) -> None:
        self.recipe_renderer = recipe_renderer
        self.settings = settings
        self.voice_cache = voice_cache
        self.voice_library = voice_library
        self.audio_processor = audio_processor or SpeechAudioProcessor(settings)
        self.jobs_dir = settings.speech_jobs_dir
        self.jobs_dir.mkdir(parents=True, exist_ok=True)
        self.job_session_factory = job_session_factory
        self._jobs: dict[str, SpeechJob] = {}
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._mark_interrupted_jobs()

    async def create_job(
        self,
        *,
        text: str,
        default_voice_id: str,
        segments: tuple[SpeechJobSegmentInput, ...],
        provider: VoiceProvider,
        model_id: str | None,
        segment_gap_ms: int | None,
        voice_settings: Mapping[str, Any] | None,
        provider_key: str | None,
    ) -> SpeechJob:
        resolved_segments = self._validate_job_input(
            text=text,
            default_voice_id=default_voice_id,
            segments=segments,
            voice_settings=voice_settings,
        )
        effective_segment_gap_ms = self._validate_segment_gap(segment_gap_ms)
        # Pin the synthesis model before persisting or starting the job. Provider
        # defaults may change before a restored job is selectively revised.
        selected_model_id = model_id.strip() if model_id and model_id.strip() else provider.default_model_id
        job_id = uuid4().hex
        job_dir = self._job_dir(job_id)
        job_dir_created = False
        now = _utc_now()
        job = SpeechJob(
            id=job_id,
            status="pending",
            text=text,
            default_voice_id=default_voice_id,
            segment_gap_ms=effective_segment_gap_ms,
            provider_id=provider.id,
            model_id=selected_model_id,
            voice_settings=dict(voice_settings) if voice_settings is not None else None,
            segments=resolved_segments,
            source_fingerprints={segment.voice_id: source_fingerprint(self.voice_library, segment.voice_id) for segment in resolved_segments},
            usage_run_id=job_id,
            created_at=now,
            updated_at=now,
        )
        try:
            job_dir.mkdir(parents=True, exist_ok=False)
            (job_dir / SEGMENTS_DIR_NAME).mkdir(parents=True, exist_ok=True)
            job_dir_created = True
            self._jobs[job_id] = job
            self._persist_job(job)
            self._tasks[job_id] = asyncio.create_task(
                self._run_job(
                    job_id,
                    provider=provider,
                    model_id=selected_model_id,
                    provider_key=provider_key,
                )
            )
            return job
        except Exception:
            self._jobs.pop(job_id, None)
            self._tasks.pop(job_id, None)
            if job_dir_created:
                shutil.rmtree(job_dir, ignore_errors=True)
            raise

    async def create_revision(
        self,
        base_job_id: str,
        *,
        replacements: tuple[SpeechSegmentReplacement, ...],
        provider: VoiceProvider,
        provider_key: str | None,
        segment_gap_ms: int | None = None,
        use_default_gap: bool = False,
    ) -> SpeechJob:
        base = self.get_job(base_job_id)
        if base.status != "success" or base_job_id in self._tasks:
            raise SpeechJobServiceError("Revisions require a successful speech job.", 409)
        if provider.id != base.provider_id:
            raise SpeechJobServiceError("A revision must use the original provider.", 422)
        if replacements and not base.model_id:
            raise SpeechJobServiceError(
                "The original model is unknown. Generate all rows before revising this recording.", 409
            )
        try:
            segments = revision_segments(base, replacements, max_text_chars=self.settings.max_text_chars)
        except ValueError as exc:
            raise SpeechJobServiceError(str(exc), 422) from exc
        gap = self._validate_segment_gap(segment_gap_ms) if use_default_gap or segment_gap_ms is not None else base.segment_gap_ms
        if not replacements and segment_gap_ms is None and not use_default_gap:
            raise SpeechJobServiceError("Choose a segment or change the handoff spacing.", 422)
        # Resolve every replacement before creating files or making provider calls.
        segments = tuple(
            replace(segment, voice_name=self.voice_library.get_asset(segment.voice_id).name)
            if segment.status == "pending" else segment
            for segment in segments
        )
        for segment in segments:
            if segment.status == "pending":
                provider.normalize_voice_settings(segment.voice_settings)
            else:
                self.segment_result_path(base_job_id, segment.id)
        job_id = uuid4().hex
        now = _utc_now()
        job = replace(
            base, id=job_id, segments=segments, text="".join(segment.text for segment in segments),
            segment_gap_ms=gap, status="pending", result_sha256=None, active_segment_id=None,
            error=None, error_code=None, error_voice_id=None, phase=None, usage_run_id=job_id,
            source_fingerprints={**base.source_fingerprints, **{segment.voice_id: source_fingerprint(self.voice_library, segment.voice_id) for segment in segments if segment.status != "success"}},
            created_at=now, updated_at=now,
        )
        job_dir = self._job_dir(job_id)
        job_dir_created = False
        try:
            job_dir.mkdir(parents=True, exist_ok=False)
            job_dir_created = True
            (job_dir / SEGMENTS_DIR_NAME).mkdir(exist_ok=False)
            for segment in segments:
                if segment.status == "success":
                    shutil.copyfile(self._segment_path(base_job_id, segment.id), self._segment_path(job_id, segment.id))
            # Stage all files before inserting the job. A failed transaction leaves no revision files.
            self._persist_job(job)
        except Exception:
            if job_dir_created:
                shutil.rmtree(job_dir, ignore_errors=True)
            raise
        self._jobs[job_id] = job
        self._tasks[job_id] = asyncio.create_task(
            self._run_job(job_id, provider=provider, model_id=base.model_id, provider_key=provider_key)
        )
        return job

    def get_job(self, job_id: str) -> SpeechJob:
        job = self._jobs.get(job_id)
        if job is not None:
            return job
        persisted_job = self._get_persisted_job(job_id)
        if persisted_job is not None:
            return persisted_job
        raise SpeechJobServiceError("Speech job was not found.", 404)

    async def close(self) -> None:
        tasks = tuple(self._tasks.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def cancel_job(self, job_id: str) -> SpeechJob:
        job = self.get_job(job_id)
        if job.status in {"success", "error", "canceled", "interrupted"}:
            return job
        task = self._tasks.get(job_id)
        if task is None:
            self._cancel_job_state(job_id)
            return self.get_job(job_id)
        task.cancel()
        await cancel_and_drain_task(task)  # type: ignore[arg-type]
        if self.get_job(job_id).status not in {"success", "error", "canceled", "interrupted"}:
            self._cancel_job_state(job_id)
        return self.get_job(job_id)

    async def regenerate_segment(
        self,
        job_id: str,
        segment_id: str,
        *,
        provider: VoiceProvider,
        provider_key: str | None,
        voice_id: str | None = None,
        voice_settings: Mapping[str, Any] | None = None,
    ) -> SpeechJob:
        job = self.get_job(job_id)
        if job.status == "running" or job_id in self._tasks:
            raise SpeechJobServiceError("Speech job is already running.", 409)
        if job.status != "success":
            raise SpeechJobServiceError("Speech segment can be regenerated only after a successful job.", 409)
        segment = self._segment(job, segment_id)
        next_voice_id = (voice_id or segment.voice_id).strip()
        asset = self.voice_library.get_asset(next_voice_id)
        next_source_fingerprint = source_fingerprint(self.voice_library, next_voice_id)
        updated_segment = replace(
            segment,
            voice_id=asset.id,
            voice_name=asset.name,
            voice_settings=(
                _copy_voice_settings(voice_settings) if voice_settings is not None else segment.voice_settings
            ),
            status="pending",
            error=None,
        )
        self._replace_segment(job_id, updated_segment)
        self._update_job(job_id, status="pending", active_segment_id=None, error=None, usage_run_id=uuid4().hex, source_fingerprints={**job.source_fingerprints, next_voice_id: next_source_fingerprint})
        next_job = self.get_job(job_id)
        self._tasks[job_id] = asyncio.create_task(
            self._run_segment_regeneration(
                job_id,
                segment_id=segment_id,
                provider=provider,
                model_id=next_job.model_id,
                provider_key=provider_key,
            )
        )
        return next_job

    async def regenerate_segments_for_voice(
        self,
        job_id: str,
        voice_id: str,
        *,
        provider: VoiceProvider,
        provider_key: str | None,
        voice_settings: Mapping[str, Any],
    ) -> SpeechJob:
        job = self.get_job(job_id)
        if job.status == "running" or job_id in self._tasks:
            raise SpeechJobServiceError("Speech job is already running.", 409)
        if job.status != "success":
            raise SpeechJobServiceError("Speech voice segments can be regenerated only after a successful job.", 409)

        target_voice_id = voice_id.strip()
        asset = self.voice_library.get_asset(target_voice_id)
        matching_segment_ids = {
            segment.id for segment in job.segments if segment.voice_id == asset.id and segment.status == "success"
        }
        if not matching_segment_ids:
            raise SpeechJobServiceError("Speech job has no successful segments for that voice.", 404)

        updated_segments = tuple(
            replace(
                segment,
                voice_settings=_copy_voice_settings(voice_settings),
                status="pending",
                error=None,
            )
            if segment.id in matching_segment_ids
            else segment
            for segment in job.segments
        )
        self._update_job(job_id, status="pending", active_segment_id=None, error=None, segments=updated_segments, usage_run_id=uuid4().hex, source_fingerprints={**job.source_fingerprints, asset.id: source_fingerprint(self.voice_library, asset.id)})
        next_job = self.get_job(job_id)
        self._tasks[job_id] = asyncio.create_task(
            self._run_voice_regeneration(
                job_id,
                voice_id=asset.id,
                provider=provider,
                model_id=next_job.model_id,
                provider_key=provider_key,
            )
        )
        return next_job

    def result_path(self, job_id: str) -> Path:
        job = self.get_job(job_id)
        path = self._job_dir(job_id) / SPEECH_RESULT_FILENAME
        if job.status != "success" or job.result_sha256 is None or not path.exists():
            raise SpeechJobServiceError("Speech job result is not ready.", 409)
        return path

    def segment_result_path(self, job_id: str, segment_id: str) -> Path:
        job = self.get_job(job_id)
        segment = self._segment(job, segment_id)
        path = self._segment_path(job_id, segment_id)
        if segment.status != "success" or segment.result_sha256 is None or not path.exists():
            raise SpeechJobServiceError("Speech segment result is not ready.", 409)
        return path

    async def _run_job(
        self,
        job_id: str,
        *,
        provider: VoiceProvider,
        model_id: str | None,
        provider_key: str | None,
    ) -> None:
        try:
            async with self._execution_scope(job_id, provider, provider_key):
                for segment in await self._scheduled_segments(job_id):
                    if segment.status == "success":
                        continue
                    await self._generate_segment(
                        job_id,
                        segment,
                        provider=provider,
                        model_id=model_id,
                        voice_settings=segment.voice_settings,
                        provider_key=provider_key,
                    )
                await self._rebuild_result(job_id)
        except asyncio.CancelledError:
            self._cancel_job_state(job_id)
            raise
        except (SpeechServiceError, SpeechAudioProcessorError, ProviderError) as exc:
            detail = getattr(exc, "detail", str(exc))
            self._fail_active_segment(job_id, detail)
            self._update_job(job_id, status="error", error=detail, error_code=getattr(exc, "code", None), error_voice_id=self._active_voice_id(job_id), active_segment_id=None)
        except Exception:
            self._fail_active_segment(job_id, "Speech job failed.")
            self._update_job(job_id, status="error", error="Speech job failed.", active_segment_id=None)
        finally:
            self._tasks.pop(job_id, None)

    async def _run_segment_regeneration(
        self,
        job_id: str,
        *,
        segment_id: str,
        provider: VoiceProvider,
        model_id: str | None,
        provider_key: str | None,
    ) -> None:
        try:
            async with self._execution_scope(job_id, provider, provider_key):
                segment = self._segment(self.get_job(job_id), segment_id)
                await self._generate_segment(
                    job_id,
                    segment,
                    provider=provider,
                    model_id=model_id,
                    voice_settings=segment.voice_settings,
                    provider_key=provider_key,
                )
                await self._rebuild_result(job_id)
        except asyncio.CancelledError:
            self._cancel_job_state(job_id)
            raise
        except (SpeechServiceError, SpeechAudioProcessorError, ProviderError) as exc:
            detail = getattr(exc, "detail", str(exc))
            self._fail_active_segment(job_id, detail)
            self._update_job(job_id, status="error", error=detail, error_code=getattr(exc, "code", None), error_voice_id=self._active_voice_id(job_id), active_segment_id=None)
        except Exception:
            self._fail_active_segment(job_id, "Speech segment regeneration failed.")
            self._update_job(job_id, status="error", error="Speech segment regeneration failed.", active_segment_id=None)
        finally:
            self._tasks.pop(job_id, None)

    async def _run_voice_regeneration(
        self,
        job_id: str,
        *,
        voice_id: str,
        provider: VoiceProvider,
        model_id: str | None,
        provider_key: str | None,
    ) -> None:
        try:
            async with self._execution_scope(job_id, provider, provider_key):
                segments = tuple(segment for segment in self.get_job(job_id).segments if segment.voice_id == voice_id)
                for segment in segments:
                    await self._generate_segment(
                        job_id,
                        segment,
                        provider=provider,
                        model_id=model_id,
                        voice_settings=segment.voice_settings,
                        provider_key=provider_key,
                    )
                await self._rebuild_result(job_id)
        except asyncio.CancelledError:
            self._cancel_job_state(job_id)
            raise
        except (SpeechServiceError, SpeechAudioProcessorError, ProviderError) as exc:
            detail = getattr(exc, "detail", str(exc))
            self._fail_active_segment(job_id, detail)
            self._update_job(job_id, status="error", error=detail, error_code=getattr(exc, "code", None), error_voice_id=self._active_voice_id(job_id), active_segment_id=None)
        except Exception:
            self._fail_active_segment(job_id, "Speech voice regeneration failed.")
            self._update_job(job_id, status="error", error="Speech voice regeneration failed.", active_segment_id=None)
        finally:
            self._tasks.pop(job_id, None)

    def _active_voice_id(self, job_id):
        job = self.get_job(job_id)
        return next((s.voice_id for s in job.segments if s.id == job.active_segment_id), None)

    @asynccontextmanager
    async def _execution_scope(self, job_id, provider, provider_key):
        rotation = getattr(self.recipe_renderer, "rotation", None)
        job = self.get_job(job_id)
        remote = any(not (self.voice_library.get_asset(s.voice_id).voice_definition and
                         self.voice_library.get_asset(s.voice_id).voice_definition.engine == "qwen-mlx")
                     for s in job.segments if s.status != "success")
        self._update_job(job_id, error=None, error_code=None, error_voice_id=None)
        if rotation and remote and hasattr(provider, "management"):
            def progress(phase):
                self._update_job(job_id, phase=phase, status="pending" if phase == "waiting_for_account" else "running")
            async with rotation.operation(provider, provider_key, run_id=job.usage_run_id or job.id, on_wait=progress):
                yield
        else:
            self._update_job(job_id, status="running")
            yield

    async def _scheduled_segments(self, job_id):
        rotation = getattr(self.recipe_renderer, "rotation", None)
        resident = set()
        if rotation and rotation.current.get():
            execution = rotation.current.get()
            samples, _, _ = rotation.resources()
            for sample in samples.values():
                resource = await rotation._adopt(execution, sample)
                if resource.voice_id:
                    resident.add(resource.sample_hash)
        return grouped_segments(self.get_job(job_id).segments, self.voice_library, resident)

    async def resume_job(self, job_id, *, provider, provider_key):
        job = self.get_job(job_id)
        if job_id in self._tasks:
            return job
        if job.status not in {"error", "canceled", "interrupted"}:
            raise SpeechJobServiceError("Only incomplete jobs can be resumed.", 409)
        for segment in job.segments:
            if segment.status == "success":
                path = self._segment_path(job_id, segment.id)
                if not path.is_file() or sample_hash(path.read_bytes()) != segment.result_sha256:
                    raise SpeechJobServiceError("Retained audio is missing or changed. Start a new generation.", 409)
            else:
                expected = job.source_fingerprints.get(segment.voice_id)
                if not expected or source_fingerprint(self.voice_library, segment.voice_id) != expected:
                    raise SpeechJobServiceError("Voice sources changed or this job lacks a source snapshot. Start a new generation.", 409)
        segments = tuple(segment if segment.status == "success" else replace(segment, status="pending", error=None) for segment in job.segments)
        self._update_job(job_id, segments=segments, status="pending", phase="waiting_for_account", error=None, error_code=None, error_voice_id=None)
        self._tasks[job_id] = asyncio.create_task(self._run_job(job_id, provider=provider, model_id=job.model_id, provider_key=provider_key))
        return self.get_job(job_id)

    async def _generate_segment(
        self,
        job_id: str,
        segment: SpeechJobSegment,
        *,
        provider: VoiceProvider,
        model_id: str | None,
        voice_settings: Mapping[str, Any] | None,
        provider_key: str | None,
    ) -> None:
        self._replace_segment(job_id, replace(segment, status="running", error=None))
        self._update_job(job_id, active_segment_id=segment.id, phase="generating")
        expected = self.get_job(job_id).source_fingerprints.get(segment.voice_id)
        if expected and source_fingerprint(self.voice_library, segment.voice_id) != expected:
            raise SpeechServiceError("Voice sources changed after this job was created. Start a new generation.",
                                     409, "voice_source_changed")
        speech = await generate_speech(
            text=segment.text,
            voice_id=segment.voice_id,
            model_id=model_id,
            provider_key=provider_key,
            voice_settings=voice_settings,
            settings=self.settings,
            provider=provider,
            voice_cache=self.voice_cache,
            voice_library=self.voice_library,
            is_disconnected=_never_disconnected,
            recipe_renderer=self.recipe_renderer,
        )
        segment_path = self._segment_path(job_id, segment.id)
        segment_path.write_bytes(speech.audio)
        self._replace_segment(
            job_id,
            replace(
                segment,
                status="success",
                generation_count=segment.generation_count + 1,
                character_count=speech.character_count,
                request_id=speech.request_id,
                cache_state=speech.cache_state,
                result_sha256=sample_hash(speech.audio),
                provider_id=speech.provider_id, model_id=speech.model_id, content_type=speech.content_type,
                voice_definition=speech.voice_definition.payload() if speech.voice_definition else None,
                error=None,
            ),
        )

    async def _rebuild_result(self, job_id: str) -> None:
        job = self.get_job(job_id)
        segment_paths = tuple(self._segment_path(job_id, segment.id) for segment in job.segments)
        self._update_job(job_id, active_segment_id=None)
        output_path = self._job_dir(job_id) / SPEECH_RESULT_FILENAME
        windows = tuple((segment.start_time_ms, segment.end_time_ms) for segment in job.segments)
        try:
            timed = validate_cue_windows(windows)
        except ValueError as exc:
            raise SpeechAudioProcessorError(str(exc), 422) from exc
        if timed:
            await self.audio_processor.assemble_timed(segment_paths, output_path, windows=windows)
        else:
            await self.audio_processor.concatenate(segment_paths, output_path, segment_gap_ms=job.segment_gap_ms)
        result_content = (self._job_dir(job_id) / SPEECH_RESULT_FILENAME).read_bytes()
        self._update_job(
            job_id,
            status="success",
            active_segment_id=None,
            result_sha256=sample_hash(result_content),
            error=None,
        )

    def _validate_job_input(
        self,
        *,
        text: str,
        default_voice_id: str,
        segments: tuple[SpeechJobSegmentInput, ...],
        voice_settings: Mapping[str, Any] | None,
    ) -> tuple[SpeechJobSegment, ...]:
        if not text.strip():
            raise SpeechJobServiceError("Text is required.", 422)
        if len(text) > self.settings.max_text_chars:
            raise SpeechJobServiceError(f"Text must be {self.settings.max_text_chars} characters or fewer.", 422)
        if not default_voice_id.strip():
            raise SpeechJobServiceError("Default voice is required.", 422)
        self.voice_library.get_asset(default_voice_id)
        if not segments:
            raise SpeechJobServiceError("At least one speech segment is required.", 422)
        if "".join(segment.text for segment in segments) != text:
            raise SpeechJobServiceError("Speech segments must exactly match the submitted text.", 422)

        try:
            validate_cue_windows([(segment.start_time_ms, segment.end_time_ms) for segment in segments])
        except ValueError as exc:
            raise SpeechJobServiceError(str(exc), 422) from exc

        resolved_segments: list[SpeechJobSegment] = []
        seen_ids: set[str] = set()
        for index, segment in enumerate(segments):
            if not segment.text.strip():
                raise SpeechJobServiceError("Speech segments must contain speakable text.", 422)
            asset = self.voice_library.get_asset(segment.voice_id)
            segment_id = _segment_id(segment.client_segment_id, seen_ids)
            seen_ids.add(segment_id)
            segment_voice_settings = segment.voice_settings if segment.voice_settings is not None else voice_settings
            if asset.voice_definition and asset.voice_definition.engine == "qwen-mlx":
                if segment.voice_settings:
                    raise SpeechJobServiceError("Provider tuning does not apply to local Qwen voices.", 422)
                segment_voice_settings = None
            resolved_segments.append(
                SpeechJobSegment(
                    id=segment_id,
                    index=index,
                    text=segment.text,
                    voice_id=asset.id,
                    voice_name=asset.name,
                    assignment_kind=segment.assignment_kind,
                    voice_settings=_copy_voice_settings(segment_voice_settings),
                    start_time_ms=segment.start_time_ms,
                    end_time_ms=segment.end_time_ms,
                )
            )
        return tuple(resolved_segments)

    def _validate_segment_gap(self, segment_gap_ms: int | None) -> int:
        if segment_gap_ms is None:
            return self.settings.speech_job_segment_gap_ms
        if segment_gap_ms < 0:
            raise SpeechJobServiceError("Speech segment gap must be a non-negative integer.", 422)
        return segment_gap_ms

    def _cancel_job_state(self, job_id: str) -> None:
        job = self.get_job(job_id)
        canceled_segments = []
        for segment in job.segments:
            if segment.status in {"pending", "running"}:
                canceled_segments.append(replace(segment, status="canceled", error="Speech generation was canceled."))
            else:
                canceled_segments.append(segment)
        self._update_job(
            job_id,
            status="canceled",
            segments=tuple(canceled_segments),
            active_segment_id=None,
            error="Speech generation was canceled.",
        )

    def _fail_active_segment(self, job_id: str, detail: str) -> None:
        job = self.get_job(job_id)
        if job.active_segment_id is None:
            return
        segment = self._segment(job, job.active_segment_id)
        self._replace_segment(job_id, replace(segment, status="error", error=detail))

    def _update_job(self, job_id: str, **changes: object) -> None:
        job = self.get_job(job_id)
        if changes.get("status") in {"success", "error", "canceled", "interrupted"}:
            changes["phase"] = None
        updated_job = replace(job, updated_at=_utc_now(), **changes)
        self._jobs[job_id] = updated_job
        self._persist_job(updated_job)

    def _replace_segment(self, job_id: str, segment: SpeechJobSegment) -> None:
        job = self.get_job(job_id)
        segments = tuple(candidate if candidate.id != segment.id else segment for candidate in job.segments)
        self._update_job(job_id, segments=segments)

    def _segment(self, job: SpeechJob, segment_id: str) -> SpeechJobSegment:
        for segment in job.segments:
            if segment.id == segment_id:
                return segment
        raise SpeechJobServiceError("Speech segment was not found.", 404)

    def _job_dir(self, job_id: str) -> Path:
        return self.jobs_dir / job_id

    def _segment_path(self, job_id: str, segment_id: str) -> Path:
        return self._job_dir(job_id) / SEGMENTS_DIR_NAME / f"{segment_id}.mp3"

    def _persist_job(self, job: SpeechJob) -> None:
        if self.job_session_factory is None:
            return
        with unit_of_work(self.job_session_factory) as session:
            SqlAlchemySpeechGenerationJobRepository(session).save_job(job)

    def _get_persisted_job(self, job_id: str) -> SpeechJob | None:
        if self.job_session_factory is None:
            return None
        with unit_of_work(self.job_session_factory) as session:
            return SqlAlchemySpeechGenerationJobRepository(session).get_job(job_id)

    def _mark_interrupted_jobs(self) -> None:
        if self.job_session_factory is None:
            return
        with unit_of_work(self.job_session_factory) as session:
            SqlAlchemySpeechGenerationJobRepository(session).mark_active_jobs_interrupted()


class SpeechJobSegmentInput:
    def __init__(
        self,
        *,
        text: str,
        voice_id: str,
        assignment_kind: SpeechSegmentAssignmentKind,
        client_segment_id: str | None = None,
        start_time_ms: int | None = None,
        end_time_ms: int | None = None,
        voice_settings: Mapping[str, Any] | None = None,
    ) -> None:
        self.start_time_ms = start_time_ms
        self.end_time_ms = end_time_ms
        self.client_segment_id = client_segment_id
        self.text = text
        self.voice_id = voice_id
        self.assignment_kind = "default" if assignment_kind == "default" else "assigned"
        self.voice_settings = _copy_voice_settings(voice_settings)


async def _never_disconnected() -> bool:
    return False


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _copy_voice_settings(voice_settings: Mapping[str, Any] | None) -> dict[str, object] | None:
    return dict(voice_settings) if voice_settings is not None else None


def _segment_id(candidate: str | None, existing_ids: set[str]) -> str:
    normalized = (candidate or "").strip()
    if normalized and normalized not in existing_ids and SEGMENT_ID_PATTERN.fullmatch(normalized):
        return normalized
    while True:
        generated = uuid4().hex
        if generated not in existing_ids:
            return generated
