from __future__ import annotations

from fastapi import APIRouter, Header, HTTPException
from fastapi.responses import FileResponse

from ...providers import ProviderError, ProviderRegistry, VOICE_PROVIDER_KEY_HEADER
from ...services.speech_audio import SPEECH_RESULT_CONTENT_TYPE
from ...services.speech_jobs import SpeechJobSegmentInput, SpeechJobService, SpeechJobServiceError
from ...services.speech_revisions import SpeechSegmentReplacement
from ..schemas import CreateSpeechJobRequest, CreateSpeechRevisionRequest, RegenerateSpeechSegmentRequest, RegenerateSpeechVoiceRequest
from ..serializers import speech_job_payload


def create_speech_jobs_router(
    provider_registry: ProviderRegistry,
    speech_jobs: SpeechJobService,
) -> APIRouter:
    router = APIRouter()

    @router.post("/api/speech/jobs", status_code=202)
    async def create_speech_job(
        request: CreateSpeechJobRequest,
        provider_key: str | None = Header(default=None, alias=VOICE_PROVIDER_KEY_HEADER),
    ) -> dict[str, object]:
        try:
            provider = provider_registry.get(request.providerId)
            job = await speech_jobs.create_job(
                text=request.text,
                default_voice_id=request.defaultVoiceId,
                provider=provider,
                provider_key=provider_key,
                model_id=request.modelId,
                segment_gap_ms=request.segmentGapMs,
                voice_settings=request.voiceSettings,
                segments=tuple(
                    SpeechJobSegmentInput(
                        client_segment_id=segment.clientSegmentId,
                        start_time_ms=segment.startTimeMs,
                        end_time_ms=segment.endTimeMs,
                        text=segment.text,
                        voice_id=segment.voiceId,
                        assignment_kind=segment.assignmentKind,
                        voice_settings=segment.voiceSettings,
                    )
                    for segment in request.segments
                ),
            )
        except ProviderError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
        except SpeechJobServiceError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        return {"job": speech_job_payload(job)}

    @router.post("/api/speech/jobs/{job_id}/revisions", status_code=202)
    async def create_speech_revision(
        job_id: str,
        request: CreateSpeechRevisionRequest,
        provider_key: str | None = Header(default=None, alias=VOICE_PROVIDER_KEY_HEADER),
    ) -> dict[str, object]:
        try:
            base = speech_jobs.get_job(job_id)
            job = await speech_jobs.create_revision(
                job_id,
                provider=provider_registry.get(base.provider_id),
                provider_key=provider_key,
                segment_gap_ms=request.segmentGapMs,
                replacements=tuple(
                    SpeechSegmentReplacement(segment.segmentId, segment.text, segment.voiceId, segment.voiceSettings)
                    for segment in request.segments
                ),
                use_default_gap="segmentGapMs" in request.model_fields_set and request.segmentGapMs is None,
            )
        except ProviderError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
        except SpeechJobServiceError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        return {"job": speech_job_payload(job)}

    @router.post("/api/speech/jobs/{job_id}/resume", status_code=202)
    async def resume_speech_job(job_id: str, provider_key: str | None = Header(default=None, alias=VOICE_PROVIDER_KEY_HEADER)):
        try:
            existing = speech_jobs.get_job(job_id)
            job = await speech_jobs.resume_job(job_id, provider=provider_registry.get(existing.provider_id), provider_key=provider_key)
        except (ProviderError, SpeechJobServiceError) as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {"job": speech_job_payload(job)}

    @router.get("/api/speech/jobs/{job_id}")
    def speech_job(job_id: str) -> dict[str, object]:
        try:
            job = speech_jobs.get_job(job_id)
        except SpeechJobServiceError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        return {"job": speech_job_payload(job)}

    @router.post("/api/speech/jobs/{job_id}/cancel")
    async def cancel_speech_job(job_id: str) -> dict[str, object]:
        try:
            job = await speech_jobs.cancel_job(job_id)
        except SpeechJobServiceError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        return {"job": speech_job_payload(job)}

    @router.get("/api/speech/jobs/{job_id}/result")
    def speech_job_result(job_id: str) -> FileResponse:
        try:
            path = speech_jobs.result_path(job_id)
        except SpeechJobServiceError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        return FileResponse(path, filename=path.name, media_type=SPEECH_RESULT_CONTENT_TYPE)

    @router.get("/api/speech/jobs/{job_id}/segments/{segment_id}/result")
    def speech_job_segment_result(job_id: str, segment_id: str) -> FileResponse:
        try:
            path = speech_jobs.segment_result_path(job_id, segment_id)
        except SpeechJobServiceError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        segment = next(item for item in speech_jobs.get_job(job_id).segments if item.id == segment_id)
        filename = path.with_suffix(".wav").name if segment.content_type == "audio/wav" else path.name
        return FileResponse(path, filename=filename, media_type=segment.content_type)

    @router.post("/api/speech/jobs/{job_id}/segments/{segment_id}/regenerate", status_code=202)
    async def regenerate_speech_job_segment(
        job_id: str,
        segment_id: str,
        request: RegenerateSpeechSegmentRequest,
        provider_key: str | None = Header(default=None, alias=VOICE_PROVIDER_KEY_HEADER),
    ) -> dict[str, object]:
        try:
            existing_job = speech_jobs.get_job(job_id)
            provider = provider_registry.get(existing_job.provider_id)
            job = await speech_jobs.regenerate_segment(
                job_id,
                segment_id,
                provider=provider,
                provider_key=provider_key,
                voice_id=request.voiceId,
                voice_settings=request.voiceSettings,
            )
        except ProviderError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
        except SpeechJobServiceError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        return {"job": speech_job_payload(job)}

    @router.post("/api/speech/jobs/{job_id}/voices/{voice_id}/regenerate", status_code=202)
    async def regenerate_speech_job_voice_segments(
        job_id: str,
        voice_id: str,
        request: RegenerateSpeechVoiceRequest,
        provider_key: str | None = Header(default=None, alias=VOICE_PROVIDER_KEY_HEADER),
    ) -> dict[str, object]:
        try:
            existing_job = speech_jobs.get_job(job_id)
            provider = provider_registry.get(existing_job.provider_id)
            job = await speech_jobs.regenerate_segments_for_voice(
                job_id,
                voice_id,
                provider=provider,
                provider_key=provider_key,
                voice_settings=request.voiceSettings,
            )
        except ProviderError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
        except SpeechJobServiceError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        return {"job": speech_job_payload(job)}

    return router
