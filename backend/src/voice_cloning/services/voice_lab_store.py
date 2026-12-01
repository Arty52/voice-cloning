"""Private runtime preview state; provider keys are never part of this store."""
import json
from pathlib import Path
import re
import shutil

from ..voice_lab_client import VoiceLabError


class VoiceLabStore:
    def __init__(self, root: Path):
        self.root = root
        root.mkdir(parents=True, exist_ok=True)
        self.jobs = {}
        for path in root.glob("*/job.json"):
            try:
                job = json.loads(path.read_text())
                if not re.fullmatch(r"[a-f0-9]{32}", job["id"]) or path.parent.name != job["id"]:
                    continue
                if job["status"] in {"pending", "running"}:
                    job.update(status="interrupted", error="The API restarted. Render a fresh preview.")
                if job.get("promotionPending"):
                    job["promotionUncertain"] = True
                    job["promotionPending"] = False
                job["saving"] = False
                self.jobs[job["id"]] = job
                self.save(job)
            except (OSError, KeyError, ValueError, TypeError):
                continue

    def get(self, job_id):
        if job_id not in self.jobs:
            raise VoiceLabError("Voice Lab preview was not found.", 404)
        return self.jobs[job_id]

    def save(self, job):
        directory = self.root / job["id"]
        directory.mkdir(exist_ok=True)
        temp = directory / "job.tmp"
        temp.write_text(json.dumps(job, allow_nan=False))
        temp.replace(directory / "job.json")
        self.jobs[job["id"]] = job

    def path(self, job_id, filename):
        self.get(job_id)
        root = (self.root / job_id).resolve()
        path = (root / filename).resolve()
        if path.parent != root:
            raise VoiceLabError("Invalid preview artifact.", 500)
        return path

    def delete(self, job_id):
        self.jobs.pop(job_id, None)
        shutil.rmtree(self.root / job_id, ignore_errors=True)

    def reserve_capacity(self):
        if len(self.jobs) < 50:
            return
        for job in tuple(self.jobs.values()):
            if job["status"] not in {"running", "pending"} and not job.get("saving"):
                self.delete(job["id"])
                return
        raise VoiceLabError("Voice Lab is busy. Finish or cancel an existing preview.", 409)
