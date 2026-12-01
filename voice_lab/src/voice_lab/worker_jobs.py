"""A bounded single-job queue with hard cancellation and restart recovery."""
import asyncio
import json
import multiprocessing as mp
from pathlib import Path
import queue
import shutil
import time

from .native import inference_process


class JobManager:
    def __init__(self, root: Path, models_root: Path, *, process_target=inference_process, timeout=600):
        self.root, self.models_root, self.timeout = root, models_root, timeout
        self.process_target = process_target
        self.context = mp.get_context("spawn")
        self.process = self.incoming = self.outgoing = None
        self.jobs = {}
        self.active = self.task = None
        self.lifecycle_lock = asyncio.Lock()
        (root / "jobs").mkdir(parents=True, exist_ok=True)
        for directory in (root / "jobs").iterdir():
            if not directory.is_dir():
                continue
            try:
                job = json.loads((directory / "status.json").read_text())
                if job["status"] in ("uploading", "running"):
                    job.update(status="interrupted", error="The native worker restarted. Render a new preview.")
                    for path in directory.iterdir():
                        if path.name != "status.json":
                            path.unlink(missing_ok=True)
                self.jobs[job["id"]] = job
                self._save(job)
            except (OSError, ValueError, KeyError):
                shutil.rmtree(directory, ignore_errors=True)
        self._prune()

    def _save(self, job):
        directory = self.root / "jobs" / job["id"]
        directory.mkdir(exist_ok=True)
        temporary = directory / "status.tmp"
        temporary.write_text(json.dumps(job))
        temporary.replace(directory / "status.json")

    def _prune(self):
        while len(self.jobs) > 50:
            job_id = next(iter(self.jobs))
            self.jobs.pop(job_id)
            shutil.rmtree(self.root / "jobs" / job_id, ignore_errors=True)

    def reserve(self, job_id, fingerprint):
        job = {"id": job_id, "status": "uploading", "result": None, "error": None,
               "fingerprint": fingerprint}
        self.jobs[job_id] = job
        self.active = job_id
        self._save(job)
        return job

    def start(self, job_id, options):
        job = self.jobs[job_id]
        job["status"] = "running"
        self._save(job)
        self.task = asyncio.create_task(self._run(job_id, options))
        return job

    async def stop_worker(self):
        process, self.process = self.process, None
        if process is not None:
            if process.is_alive():
                process.terminate()
            await asyncio.to_thread(process.join, 2)
            if process.is_alive():
                process.kill()
                await asyncio.to_thread(process.join, 2)
            process.close()
        for channel in (self.incoming, self.outgoing):
            if channel is not None:
                channel.cancel_join_thread()
                channel.close()
        self.incoming = self.outgoing = None

    async def _run(self, job_id, options):
        job = self.jobs[job_id]
        directory = self.root / "jobs" / job_id
        started = time.monotonic()
        try:
            if self.process is None or not self.process.is_alive():
                await self.stop_worker()
                self.incoming, self.outgoing = self.context.Queue(), self.context.Queue()
                self.process = self.context.Process(target=self.process_target,
                    args=(str(self.models_root), self.incoming, self.outgoing), daemon=True)
                self.process.start()
            self.incoming.put((job_id, str(directory), options))
            while True:
                if time.monotonic() - started > self.timeout or not self.process.is_alive():
                    raise RuntimeError("Native synthesis timed out or stopped. Retry the preview.")
                try:
                    event_id, status, result = self.outgoing.get_nowait()
                except queue.Empty:
                    await asyncio.sleep(.05)
                    continue
                if event_id != job_id:
                    continue
                job.update(status=status, result=result if status == "success" else None,
                           error=result if status != "success" else None)
                break
        except asyncio.CancelledError:
            await self.stop_worker()
            job.update(status="canceled", error="Synthesis was canceled.")
        except Exception:
            await self.stop_worker()
            job.update(status="error", error="Native synthesis timed out or stopped. Retry the preview.")
        finally:
            if job["status"] != "success":
                for path in directory.iterdir():
                    if path.name != "status.json":
                        path.unlink(missing_ok=True)
            job["elapsedSeconds"] = time.monotonic() - started
            self._save(job)
            self.active = None
            self._prune()

    async def cancel(self, job_id):
        async with self.lifecycle_lock:
            return await self._cancel(job_id)

    async def _cancel(self, job_id):
        if job_id not in self.jobs:
            return None
        if self.active == job_id:
            task = self.task
            if task is not None:
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    await self.stop_worker()
            self.jobs[job_id].update(status="canceled", error="Synthesis was canceled.")
            for path in (self.root / "jobs" / job_id).iterdir():
                if path.name != "status.json":
                    path.unlink(missing_ok=True)
            self._save(self.jobs[job_id])
            if self.active == job_id:
                self.active = None
            if self.task is task:
                self.task = None
        return self.jobs[job_id]

    async def delete(self, job_id):
        async with self.lifecycle_lock:
            await self._cancel(job_id)
            self.jobs.pop(job_id, None)
            shutil.rmtree(self.root / "jobs" / job_id, ignore_errors=True)
