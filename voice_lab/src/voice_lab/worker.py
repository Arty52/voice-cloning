"""Private authenticated native service; accepts audio bytes, never filesystem paths."""
import asyncio
import hmac
import json
from contextlib import asynccontextmanager
from pathlib import Path
import re

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import ValidationError

from .native import capabilities
from .worker_contracts import MAX_REQUEST_BYTES, SynthesisRequest, ProcessRequest, request_fingerprint
from .dsp import binary_path
from .worker_jobs import JobManager


def create_app(root: Path, models_root: Path | None = None, *, manager=None, capability_reader=capabilities):
    reservation_lock = asyncio.Lock()
    models_root = models_root or root
    token = (root / "token").read_text().strip()
    if len(token) < 32:
        raise ValueError("Initialize a valid worker authentication token first.")
    jobs = manager or JobManager(root, models_root)

    @asynccontextmanager
    async def lifespan(app):
        yield
        if jobs.active:
            await jobs.cancel(jobs.active)
        await jobs.stop_worker()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.jobs = jobs

    def authorize(authorization: str | None = Header(None)):
        if not hmac.compare_digest(authorization or "", "Bearer " + token):
            raise HTTPException(401, "Worker authentication required.")

    @app.get("/v1/capabilities", dependencies=[Depends(authorize)])
    async def describe():
        try:
            binary_path(root)
            dsp_ready = True
        except ValueError:
            dsp_ready = False
        return {**capability_reader(models_root), "dspReady": dsp_ready}

    @app.post("/v1/jobs", dependencies=[Depends(authorize)], status_code=202)
    async def create(request: Request, idempotency_key: str = Header()):
        if not re.fullmatch(r"[a-f0-9]{32}", idempotency_key):
            raise HTTPException(422, "Invalid job identifier.")
        if jobs.active and jobs.active != idempotency_key:
            raise HTTPException(409, "The local voice engine is busy.")
        data = bytearray()
        async for chunk in request.stream():
            if len(data) + len(chunk) > MAX_REQUEST_BYTES:
                raise HTTPException(413, "Worker request exceeds the size limit.")
            data.extend(chunk)
        try:
            body = json.loads(data)
            if not isinstance(body, dict):
                raise ValueError("Expected an object.")
            if body.get("operation") == "process":
                options = ProcessRequest.model_validate(body)
                decoded = [options.audio.decode(64 * 1024 * 1024)]
                native_options = {"operation": "process", "settings": options.settings.model_dump()}
            else:
                options = SynthesisRequest.model_validate(body)
                if len(options.sources) == 1 and options.weightB != 0:
                    raise ValueError("A blend weight requires two sources.")
                decoded = [source.decode() for source in options.sources]
                native_options = {"operation": "synthesize", "sourceCount": len(decoded), "text": options.text,
                                  "weightB": options.weightB, "seed": options.seed}
        except (ValidationError, ValueError):
            raise HTTPException(422, "Invalid voice settings or source audio.") from None
        digest = request_fingerprint(options)
        async with reservation_lock:
            if idempotency_key in jobs.jobs:
                job = jobs.jobs[idempotency_key]
                if job["fingerprint"] != digest:
                    raise HTTPException(409, "Job identifier belongs to different inputs.")
                return job
            # Recheck after the awaited upload; another request may have started.
            if jobs.active:
                raise HTTPException(409, "The local voice engine is busy.")
            if isinstance(options, ProcessRequest):
                try:
                    binary_path(root)
                except ValueError:
                    raise HTTPException(503, "Build the native acoustic processor first.") from None
            elif not capability_reader(models_root)["ready"]:
                raise HTTPException(503, "Prepare the local Qwen engine before rendering.")
            jobs.reserve(idempotency_key, digest)
            directory = root / "jobs" / idempotency_key
            try:
                for index, content in enumerate(decoded):
                    (directory / f"input-{index}").write_bytes(content)
                return jobs.start(idempotency_key, native_options)
            except BaseException:
                await jobs.delete(idempotency_key)
                raise

    def get_job(job_id):
        if job_id not in jobs.jobs:
            raise HTTPException(404, "Worker job not found.")
        return jobs.jobs[job_id]

    @app.get("/v1/jobs/{job_id}", dependencies=[Depends(authorize)])
    async def status(job_id: str):
        return get_job(job_id)

    @app.get("/v1/jobs/{job_id}/audio", dependencies=[Depends(authorize)])
    async def audio(job_id: str):
        if get_job(job_id)["status"] != "success":
            raise HTTPException(409, "Rendered audio is not ready.")
        path = root / "jobs" / job_id / "result.wav"
        if not path.is_file():
            raise HTTPException(410, "Rendered audio is no longer available.")
        return FileResponse(path, media_type="audio/wav")

    @app.delete("/v1/jobs/{job_id}", dependencies=[Depends(authorize)])
    async def delete(job_id: str):
        get_job(job_id)
        await jobs.delete(job_id)
        return {"deleted": True}

    @app.post("/v1/shutdown", dependencies=[Depends(authorize)])
    async def shutdown():
        import asyncio
        import os
        import signal
        asyncio.get_running_loop().call_later(.2, os.kill, os.getpid(), signal.SIGTERM)
        return {"stopping": True}

    return app
