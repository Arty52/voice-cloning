# Local Voice Engine

Qwen runs in an optional native Apple Silicon process. The existing API and frontend remain on ports 6420 and 4340; the authenticated worker listens only on loopback port 6422. It never receives provider keys. No models download during inference.

Use the pinned environment from [Blend Evaluation](VOICE_BLEND_EVALUATION.md), then install the HTTP worker extra:

```sh
uv pip install --python storage/voice-lab-evaluation/environments/qwen/bin/python -e 'voice_lab[worker]'
storage/voice-lab-evaluation/environments/qwen/bin/python -m voice_lab.worker_cli init
storage/voice-lab-evaluation/environments/qwen/bin/python -m voice_lab.worker_cli prepare
storage/voice-lab-evaluation/environments/qwen/bin/python -m voice_lab.worker_cli start
storage/voice-lab-evaluation/environments/qwen/bin/python -m voice_lab.worker_cli doctor
```

If the qualification models are already prepared, pass `--models-root storage/voice-lab-evaluation` to start/doctor instead of preparing another copy. Token files are created with mode 0600 and are never printed. Configure the API with `VOICE_LAB_WORKER_URL=http://127.0.0.1:6422`; Docker Desktop uses `http://host.docker.internal:6422`. Set `VOICE_LAB_WORKER_TOKEN_PATH` to the worker's token file as seen by the API (normally `/app/storage/voice-lab-worker/token` in Docker). Restart the API after changing its environment.

The worker serializes synthesis, retains at most 50 job results, and deletes jobs after the API collects them. Cancellation terminates the inference process and discards its queues; the next job loads a fresh engine. Restart marks unfinished jobs interrupted and removes partial source/output files. Long text is divided at word boundaries into bounded chunks; small gaps separate chunks. This can affect sentence continuity and is recorded as the local engine's behavior.

Speaker embeddings are cached in memory by normalized audio hash, within one pinned model instance, with a 64-source limit. Changed samples get fresh embeddings; process restart or cancellation clears the cache. Active library sources are normalized to the first 20 seconds of mono 24 kHz audio and must include at least three seconds of non-silent speech.

Stop with `python -m voice_lab.worker_cli stop` from the same native environment. The worker root and all outputs remain ignored runtime data under `storage/`.
