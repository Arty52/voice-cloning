from contextlib import contextmanager

from fastapi import APIRouter, Header, HTTPException
from fastapi.responses import JSONResponse, Response

from ...providers import ProviderError, VOICE_PROVIDER_KEY_HEADER
from ...services.voice_lab import VoiceLabService
from ...services.voice_lab_contracts import PreviewRequest, SaveRecipeRequest
from ...voice_lab_client import VoiceLabError
from ..serializers import voice_asset_payload


@contextmanager
def service_errors():
    try:
        yield
    except (VoiceLabError, ProviderError) as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(503, "The selected voice engine is not configured.") from exc


def create_voice_lab_router(service: VoiceLabService):
    router = APIRouter(prefix="/api/voice-lab")

    @router.get("/capabilities")
    async def capabilities(provider_key: str | None = Header(None, alias=VOICE_PROVIDER_KEY_HEADER)):
        with service_errors():
            return await service.capabilities(provider_key)

    @router.post("/previews", status_code=202)
    async def start(request: PreviewRequest, provider_key: str | None = Header(None, alias=VOICE_PROVIDER_KEY_HEADER)):
        with service_errors():
            return await service.start(request, provider_key)

    @router.get("/previews/{job_id}")
    def status(job_id: str, provider_key: str | None = Header(None, alias=VOICE_PROVIDER_KEY_HEADER)):
        with service_errors():
            return service.payload(service.authorized_job(job_id, provider_key))

    @router.get("/previews/{job_id}/candidates/{candidate_id}/audio")
    def audio(job_id: str, candidate_id: str, provider_key: str | None = Header(None, alias=VOICE_PROVIDER_KEY_HEADER)):
        with service_errors():
            content, content_type = service.audio(job_id, candidate_id, provider_key)
            return Response(content, media_type=content_type, headers={"Cache-Control": "no-store"})

    @router.post("/previews/{job_id}/save", status_code=201)
    async def save(job_id: str, request: SaveRecipeRequest, provider_key: str | None = Header(None, alias=VOICE_PROVIDER_KEY_HEADER)):
        with service_errors():
            try:
                return {"voice": voice_asset_payload(await service.save(job_id, request, provider_key))}
            except ProviderError as exc:
                return JSONResponse(status_code=exc.status_code, content={"detail": str(exc), "errorCode": exc.code})

    @router.delete("/previews/{job_id}")
    async def delete(job_id: str, provider_key: str | None = Header(None, alias=VOICE_PROVIDER_KEY_HEADER)):
        with service_errors():
            await service.delete(job_id, provider_key)
            return {"deleted": True}

    return router
