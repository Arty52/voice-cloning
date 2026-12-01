# Voice Blend Feasibility

This is the first gated PR in the Voice Lab roadmap. It adds no application routes, changes no saved voices, and makes no provider calls. Its output is a private listening corpus plus a public-safe measurement summary. Passing unit tests or producing audio does **not** qualify an engine.

## Pipelines

- **Qwen/MLX:** Qwen3-TTS 1.7B Base BF16 through MLX-Audio 0.6.9 on the Apple GPU. Interpolate the two speaker embeddings linearly, keeping upstream scale and exact endpoints. A scoped, serialized instance shim supplies the blended embedding because the MLX wrapper lacks a public embedding-input argument. ICL/reference-transcript conditioning is disabled so it does not preferentially carry one source's speech into the mixture.
- **OpenVoice:** OpenVoice V1 English default-speaker TTS followed by the V2 tone-color converter on CPU. Re-extract the generated base performance's embedding in V2 space; V1 embeddings cannot be used as V2 conditioning. Each render includes both synthesis and conversion. This explicitly measures the complete OpenVoice pipeline, including the older base TTS's quality limitations.
- **Transcription diagnostic:** pinned Whisper Base English through MLX Whisper. Word error rate, insertions, deletions, and substitutions flag passages to inspect; they do not prove intelligibility, speaker identity, or perceived quality. Numbers and compounds can differ in written form despite correct speech.

Ratios are conditioning-vector weights, not guaranteed perceptual proportions. No waveform crossfading or model training is involved. Reference samples use the first 20 seconds of their active library sample, converted to mono 24 kHz PCM16, without loudness normalization or silence removal. Confirm that these excerpts represent distinct intended speakers before accepting the evaluation.

## Installation And Model Preparation

Run from the repository root on Apple Silicon macOS with native Python 3.12, `uv`, and FFmpeg. The two environments stay under ignored storage, separate from backend Python 3.14. Dependency versions are pinned in `voice_lab/requirements/`; OpenVoice's source archive and all model revisions are pinned explicitly. The Qwen environment includes the transcription diagnostic.

```sh
bash voice_lab/scripts/setup.sh qwen-mlx
bash voice_lab/scripts/setup.sh openvoice-v2

PYTHONPATH=voice_lab/src storage/voice-lab-evaluation/environments/qwen/bin/python -m voice_lab.cli prepare --engine qwen-mlx
PYTHONPATH=voice_lab/src storage/voice-lab-evaluation/environments/openvoice/bin/python -m voice_lab.cli prepare --engine openvoice-v2
PYTHONPATH=voice_lab/src storage/voice-lab-evaluation/environments/qwen/bin/python -m voice_lab.cli prepare --engine diagnostics
```

Preparation downloads several gigabytes into ignored storage. Inference runs with Hugging Face offline mode, and fails if its required artifacts are not prepared. No key is required. `VOICE_LAB_ROOT` customizes setup storage; pass the matching `--root` before the CLI subcommand. `VOICE_LAB_PYTHON` selects the native setup interpreter.

## Private Corpus

Create `storage/voice-lab-evaluation/corpus.json`. Audio paths resolve relative to the manifest. Use three distinct pairs and three distinct 10–500 character English passages. The CLI always renders five B weights: 0, 0.25, 0.5, 0.75, and 1. Default test passages are available as `voice_lab.corpus.DEFAULT_TEXTS`. Example structure below is intentionally a partial corpus and cannot qualify:

```json
{
  "schemaVersion": 1,
  "language": "en",
  "seed": 42,
  "reviewedSources": false,
  "sources": [
    {"id": "speaker-a", "audio": "inputs/voice-a.wav"},
    {"id": "speaker-b", "audio": "inputs/voice-b.wav"}
  ],
  "pairs": [{"id": "pair-1", "a": "speaker-a", "b": "speaker-b", "label": "First Pair"}],
  "texts": [{"id": "text-1", "text": "Please bring the blue folder to our meeting before lunch."}]
}
```

Sources, generated audio, raw transcripts, listening feedback, dependency caches, and detailed reports must remain in ignored storage. Do not commit the actual corpus manifest or the audition page. Public summaries intentionally exclude source names, paths, text, and content fingerprints.

## Render And Listen

Run engines sequentially to avoid competing GPU/CPU work during timing:

```sh
PYTHONPATH=voice_lab/src storage/voice-lab-evaluation/environments/qwen/bin/python -m voice_lab.cli run storage/voice-lab-evaluation/corpus.json --engine qwen-mlx --run-id comparison
PYTHONPATH=voice_lab/src storage/voice-lab-evaluation/environments/openvoice/bin/python -m voice_lab.cli run storage/voice-lab-evaluation/corpus.json --engine openvoice-v2 --run-id comparison
PYTHONPATH=voice_lab/src storage/voice-lab-evaluation/environments/qwen/bin/python -m voice_lab.cli transcribe storage/voice-lab-evaluation/runs/comparison/qwen-mlx/report.json storage/voice-lab-evaluation/runs/comparison/openvoice-v2/report.json
PYTHONPATH=voice_lab/src python3 -m voice_lab.cli audition storage/voice-lab-evaluation/runs/comparison
```

Open the resulting local `audition.html`. Choose a pair and passage, compare the source clips and blinded results, and optionally reveal engine/ratio labels. Starting one clip pauses the others. Level matching attenuates result playback; it never modifies measured audio. Review each pair across all passages and download feedback JSON for each engine.

`--limit 3` makes a partial smoke run. `--resume` continues interrupted/partial work only if source fingerprints, model revisions, code fingerprint, dependencies, and prior output hashes match. Completed renders are not repeated. Existing run IDs are never overwritten implicitly. Ctrl-C preserves completed records; the next invocation resumes in a fresh process.

## Qualification

```sh
PYTHONPATH=voice_lab/src python3 -m voice_lab.cli qualify storage/voice-lab-evaluation/runs/comparison/qwen-mlx/report.json --review storage/voice-lab-evaluation/qwen-mlx-review.json --output storage/voice-lab-evaluation/qwen-summary.json
```

Exit code 0 means the gate passed; 2 means it did not. The gate requires the complete three-pair/three-passage/five-ratio grid, finite non-silent unclipped output, transcription coverage, suitable source references, and matching human feedback accepting at least two pairs as intelligible, coherent, stable, and responsive to the ratio. Missing feedback or measurements never count as success. Human review is indispensable; an embedding-distance metric would only evaluate the representation being interpolated.

The provisional latency gate is warm-process p95 real-time factor ≤2, equivalent to rendering 15 seconds of speech within 30 seconds. Per-render wall time includes source-embedding extraction when uncached, generation, and WAV writing. The first request also records process model-load time. “Cold-process” does not mean empty OS filesystem or shader caches. Process RSS is a lifetime high-water mark, not total machine or separately measured GPU memory. Run under comparable power and background-load conditions.

Use Qwen if it qualifies. If Qwen fails and OpenVoice qualifies, use OpenVoice. If neither qualifies, stop before the remaining Voice Lab implementation and review the concrete failures with the user. There is no automatic application default change.

## Source And License Record

- MLX-Audio 0.6.9: MIT, [upstream](https://github.com/Blaizzy/mlx-audio). Qwen model revision `a6eb4f68e4b056f1215157bb696209bc82a6db48`: Apache-2.0, [model card](https://huggingface.co/mlx-community/Qwen3-TTS-12Hz-1.7B-Base-bf16).
- OpenVoice source `74a1d147b17a8c3092dd5430504bd83ef6c7eb23`: MIT, [upstream](https://github.com/myshell-ai/OpenVoice). V2 model `f36e7edfe1684461a8343844af60babc2efbb727` and V1 English base model `c70fc8b939bd1d8213994ff7c88e32be39708271` follow the upstream MIT release. The adapter initializes the base class directly to work around the upstream `enable_watermark` constructor forwarding bug. Evaluation does not load WavMark or watermark its output; synthetic provenance is retained in the private report.
- MLX Whisper 0.4.3: MIT, [upstream](https://github.com/ml-explore/mlx-examples/tree/main/whisper). Diagnostic model revision `aa0678c3466ed62c5c6114ec600a0e1f96820089`: [model card](https://huggingface.co/mlx-community/whisper-base.en-mlx).

No upstream application UI or model code is vendored into the repository. Installations retain their package licenses. The small adapter shims and workflow code are owned by this project. Revalidate adapter behavior and rerun the comparison when changing any pinned dependency or model revision.
