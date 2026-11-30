"""Native synthesis runs in one disposable process, isolated from HTTP handling."""
import os
from pathlib import Path
import re

from .catalog import QWEN, prepared_path
from .media import normalize_source


def capabilities(models_root: Path) -> dict:
    import importlib.util
    import platform
    import shutil
    reason = None
    try:
        prepared_path(models_root, QWEN)
        if platform.system() != "Darwin" or platform.machine() != "arm64":
            reason = "Qwen requires an Apple Silicon Mac."
        elif importlib.util.find_spec("mlx_audio") is None or not shutil.which("ffmpeg"):
            reason = "Install the native Qwen environment and FFmpeg."
    except (ValueError, OSError):
        reason = "Prepare the pinned Qwen model before rendering."
    return {"protocolVersion": 1, "engine": "qwen-mlx", "modelId": QWEN.repository,
            "modelRevision": QWEN.revision, "languages": ["en"], "ready": reason is None,
            "unavailableReason": reason, "maxTextCharacters": 5000}


def text_chunks(text: str, limit=240) -> list[str]:
    chunks, current = [], ""
    for word in re.findall(r"\S+", text):
        if len(word) > limit:
            raise ValueError("Speech contains a word longer than the local engine supports.")
        if current and len(current) + len(word) + 1 > limit:
            chunks.append(current)
            current = ""
        current = (current + " " + word).strip()
    if current:
        chunks.append(current)
    return chunks


def inference_process(models_root, incoming, outgoing):
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    os.environ["HF_HOME"] = str(Path(models_root) / "huggingface")
    from .engines import QwenEngine, _write_audio
    import numpy as np
    import soundfile as sf

    engine = None
    while True:
        message = incoming.get()
        if message is None:
            return
        job_id, directory, options = message
        directory = Path(directory)
        try:
            if options.get("operation") == "process":
                from .dsp import DspSettings, process_file
                metrics = process_file(directory / "input-0", directory / "result.wav",
                                       DspSettings.model_validate(options["settings"]), directory.parents[1])
                outgoing.put((job_id, "success", metrics))
                continue
            if engine is None:
                engine = QwenEngine(Path(models_root))
            sources = []
            for index in range(options["sourceCount"]):
                source = directory / f"source-{index}.wav"
                normalize_source(directory / f"input-{index}", source)
                sources.append(source)
            a, b = sources[0], sources[-1]
            parts = []
            sample_rate = None
            for index, text in enumerate(text_chunks(options["text"])):
                part = directory / "part.wav"
                engine.render(a, b, options["weightB"], text, options["seed"] + index, part)
                audio, sample_rate = sf.read(part, dtype="float32")
                if parts:
                    parts.append(np.zeros(round(.12 * sample_rate), dtype=np.float32))
                parts.append(audio)
            metrics = _write_audio(directory / "result.wav", np.concatenate(parts), sample_rate)
            if metrics["silent"] or metrics["clippedSamples"]:
                raise ValueError("Local synthesis produced silent or clipped audio. Try a different source or blend.")
            outgoing.put((job_id, "success", metrics))
        except Exception:
            # Native exceptions may contain private paths or text. Keep them off transport/logs.
            outgoing.put((job_id, "error", "Local synthesis failed. Check source audio and the prepared native environment."))
        finally:
            for pattern in ("input-*", "source-*", "part.wav"):
                for path in directory.glob(pattern):
                    path.unlink(missing_ok=True)
