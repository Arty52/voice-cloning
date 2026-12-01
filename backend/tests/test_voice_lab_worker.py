import asyncio
import base64
import hashlib
import json
from pathlib import Path
import time
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from voice_lab.native import text_chunks
from voice_lab.worker import create_app
from voice_lab.worker_jobs import JobManager


def fake_inference(root, incoming, outgoing):
    while True:
        job_id, directory, options = incoming.get()
        if options["text"] == "wait":
            time.sleep(30)
        (Path(directory) / "result.wav").write_bytes(b"rendered")
        outgoing.put((job_id, "success", {"durationSeconds": 1}))


def ready(_):
    return {"protocolVersion": 1, "engine": "qwen-mlx", "ready": True}


@pytest.fixture
def client(tmp_path):
    (tmp_path / "token").write_text("t" * 48)
    manager = JobManager(tmp_path, tmp_path, process_target=fake_inference, timeout=5)
    with TestClient(create_app(tmp_path, manager=manager, capability_reader=ready)) as c:
        c.headers["Authorization"] = "Bearer " + "t" * 48
        yield c, manager


def payload(text="hello"):
    content = b"source bytes"
    return {"text": text, "sources": [{"sha256": hashlib.sha256(content).hexdigest(),
                                       "audio": base64.b64encode(content).decode()}]}


def wait_for(client, job_id):
    for _ in range(200):
        job = client.get(f"/v1/jobs/{job_id}").json()
        if job["status"] not in ("running", "uploading"):
            return job
        time.sleep(.02)
    raise AssertionError("Worker did not finish")


def test_worker_auth_validation_idempotency_and_audio(client):
    c, manager = client
    assert c.get("/v1/capabilities", headers={"Authorization": "wrong"}).status_code == 401
    assert c.get("/v1/capabilities").json()["ready"]
    job_id = uuid4().hex
    headers = {"Idempotency-Key": job_id}
    assert c.post("/v1/jobs", json=payload(), headers=headers).status_code == 202
    assert wait_for(c, job_id)["status"] == "success"
    assert c.get(f"/v1/jobs/{job_id}/audio").content == b"rendered"
    assert c.post("/v1/jobs", json=payload(), headers=headers).json()["status"] == "success"
    assert c.post("/v1/jobs", json=payload("changed"), headers=headers).status_code == 409
    assert c.delete(f"/v1/jobs/{job_id}").status_code == 200
    assert not (manager.root / "jobs" / job_id).exists()


@pytest.mark.parametrize("change", [{"modelRevision": "other"}, {"text": " "}, {"weightB": .5},
                                   {"weightB": 2}, {"path": "/etc/passwd"}, {"sources": []},
                                   {"sources": [{"sha256": "a" * 64, "audio": "YWJj"}]}])
def test_worker_rejects_invalid_requests(client, change):
    c, manager = client
    assert c.post("/v1/jobs", json={**payload(), **change}, headers={"Idempotency-Key": uuid4().hex}).status_code == 422
    assert not manager.jobs


def test_cancel_kills_inference_and_next_job_uses_new_worker(client):
    c, manager = client
    first = uuid4().hex
    c.post("/v1/jobs", json=payload("wait"), headers={"Idempotency-Key": first})
    assert c.post("/v1/jobs", json=payload(), headers={"Idempotency-Key": uuid4().hex}).status_code == 409
    assert c.delete(f"/v1/jobs/{first}").status_code == 200
    assert manager.active is None and manager.process is None
    second = uuid4().hex
    c.post("/v1/jobs", json=payload(), headers={"Idempotency-Key": second})
    assert wait_for(c, second)["status"] == "success"


def test_restart_marks_interrupted_and_cleans_inputs(tmp_path):
    first = JobManager(tmp_path, tmp_path)
    job_id = uuid4().hex
    first.reserve(job_id, "fingerprint")
    (tmp_path / "jobs" / job_id / "input-0").write_bytes(b"private source")
    second = JobManager(tmp_path, tmp_path)
    assert second.jobs[job_id]["status"] == "interrupted"
    assert not (tmp_path / "jobs" / job_id / "input-0").exists()


def test_concurrent_deletes_share_one_complete_shutdown(tmp_path):
    async def run():
        manager = JobManager(tmp_path, tmp_path, process_target=fake_inference, timeout=5)
        job_id = uuid4().hex
        manager.reserve(job_id, "fingerprint")
        manager.start(job_id, {"text": "wait"})
        while manager.process is None:
            await asyncio.sleep(.01)
        entered, release = asyncio.Event(), asyncio.Event()
        original_stop = manager.stop_worker
        stops = 0
        async def delayed_stop():
            nonlocal stops
            stops += 1
            entered.set()
            await release.wait()
            await original_stop()
        manager.stop_worker = delayed_stop
        first = asyncio.create_task(manager.delete(job_id))
        await asyncio.wait_for(entered.wait(), 2)
        second = asyncio.create_task(manager.delete(job_id))
        await asyncio.sleep(0)
        release.set()
        await asyncio.wait_for(asyncio.gather(first, second), 5)
        assert stops == 1
        assert manager.active is manager.task is manager.process is None
        assert job_id not in manager.jobs
        assert not (tmp_path / "jobs" / job_id).exists()
        await manager.delete(job_id)
    asyncio.run(run())


def test_chunks_are_bounded_and_preserve_words():
    text = "A longer sentence with useful words. " * 30
    chunks = text_chunks(text)
    assert len(chunks) > 1 and all(len(s) <= 240 for s in chunks)
    assert " ".join(chunks).split() == text.split()
    with pytest.raises(ValueError):
        text_chunks("a" * 241)



def test_concurrent_uploads_admit_only_one_job(tmp_path):
    import httpx
    async def run():
        (tmp_path / "token").write_text("t" * 48)
        manager = JobManager(tmp_path, tmp_path, process_target=fake_inference, timeout=5)
        app = create_app(tmp_path, manager=manager, capability_reader=ready)
        barrier = asyncio.Event()
        arrived = 0
        async def upload():
            nonlocal arrived
            encoded = json.dumps(payload("wait")).encode()
            yield encoded[:20]
            arrived += 1
            if arrived == 2:
                barrier.set()
            await barrier.wait()
            yield encoded[20:]
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://worker",
                                    headers={"Authorization": "Bearer " + "t" * 48}) as client:
            results = await asyncio.gather(*(client.post("/v1/jobs", content=upload(),
                headers={"Idempotency-Key": uuid4().hex}) for _ in range(2)))
            assert sorted(response.status_code for response in results) == [202, 409]
            assert len(manager.jobs) == 1
            await manager.delete(manager.active)
    asyncio.run(run())


def test_worker_fingerprint_uses_validated_hashes_without_audio_payload():
    from voice_lab.worker_contracts import SynthesisRequest, request_fingerprint
    first = SynthesisRequest.model_validate(payload())
    second = first.model_copy(update={"sources": (first.sources[0].model_copy(update={"audio": "not serialized"}),)})
    assert request_fingerprint(first) == request_fingerprint(second)
    assert request_fingerprint(first) != request_fingerprint(first.model_copy(update={"text": "different"}))
