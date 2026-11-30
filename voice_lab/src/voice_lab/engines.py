"""Offline inference adapters. Heavy dependencies load only inside their engine."""
from importlib.metadata import PackageNotFoundError, distribution, version
import json
from pathlib import Path
import threading
import time

from .blending import blend_vectors, conditioned_speaker
from .catalog import OPENVOICE, OPENVOICE_BASE, OPENVOICE_SOURCE_REVISION, QWEN, prepared_path
from .media import audio_metrics, fingerprint


def _write_audio(path: Path, audio, sample_rate: int) -> dict:
    import soundfile as sf

    metrics = audio_metrics(audio, sample_rate)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Float WAV retains out-of-range samples for honest clipping measurements.
    sf.write(path, audio, sample_rate, subtype="FLOAT")
    return {**metrics, "sha256": fingerprint(path)}


class QwenEngine:
    id = "qwen-mlx"

    def __init__(self, root: Path):
        try:
            installed_version = version("mlx-audio")
        except PackageNotFoundError:
            installed_version = None
        if installed_version != "0.6.9":
            raise ValueError("The evaluated Qwen adapter requires mlx-audio 0.6.9.")
        path = prepared_path(root, QWEN)
        from mlx_audio.tts.utils import load_model

        self.model = load_model(path)
        self.embeddings = {}
        self.lock = threading.Lock()

    def _embedding(self, path: Path):
        import mlx.core as mx
        from mlx_audio.utils import load_audio

        key = fingerprint(path)
        if key not in self.embeddings:
            audio = load_audio(str(path), sample_rate=24000)
            vector = self.model.extract_speaker_embedding(audio)
            mx.eval(vector)
            self.embeddings[key] = (vector.shape, vector.reshape(-1).tolist())
            if len(self.embeddings) > 64:
                del self.embeddings[next(iter(self.embeddings))]
        return self.embeddings[key]

    def render(self, a: Path, b: Path, weight_b: float, text: str, seed: int, output: Path) -> dict:
        import mlx.core as mx
        import numpy as np

        with self.lock:
            started = time.perf_counter()
            shape_a, vector_a = self._embedding(a)
            shape_b, vector_b = self._embedding(b)
            if shape_a != shape_b:
                raise ValueError("Speaker embedding shapes differ.")
            vector = mx.array(blend_vectors(vector_a, vector_b, weight_b)).reshape(shape_a)
            mx.random.seed(seed)
            with conditioned_speaker(self.model, vector):
                results = list(self.model.generate(
                    text=text, ref_audio=str(a), ref_text=None, lang_code="english",
                    max_tokens=512, temperature=0.7, top_k=50, top_p=1.0,
                    repetition_penalty=1.05, verbose=False, stream=False, split_pattern="",
                ))
                if not results or any(result.token_count >= 512 for result in results):
                    raise ValueError("Generation was empty or reached the token limit.")
                audio = np.concatenate([np.asarray(result.audio) for result in results])
            metrics = _write_audio(output, audio, results[0].sample_rate)
            return {**metrics, "renderSeconds": time.perf_counter() - started,
                    "device": "apple-gpu", "pipeline": "qwen-x-vector-linear-v1"}


class OpenVoiceEngine:
    id = "openvoice-v2"

    def __init__(self, root: Path):
        try:
            provenance = json.loads(distribution("myshell-openvoice").read_text("direct_url.json") or "{}")
        except (PackageNotFoundError, json.JSONDecodeError):
            provenance = {}
        if provenance.get("url") != f"https://github.com/myshell-ai/OpenVoice/archive/{OPENVOICE_SOURCE_REVISION}.zip":
            raise ValueError("Install the pinned OpenVoice source archive before evaluation.")
        converter = prepared_path(root, OPENVOICE) / "converter"
        base = prepared_path(root, OPENVOICE_BASE) / "checkpoints/base_speakers/EN"
        from openvoice.api import BaseSpeakerTTS, OpenVoiceBaseClass, ToneColorConverter
        import torch

        torch.set_num_threads(4)
        self.base = BaseSpeakerTTS(str(base / "config.json"), device="cpu")
        self.base.load_ckpt(str(base / "checkpoint.pth"))
        class EvaluationConverter(ToneColorConverter):
            def __init__(self, config_path):
                # Upstream forwards enable_watermark to a base that rejects it.
                # Initialize only the offline converter; no implicit WavMark download.
                OpenVoiceBaseClass.__init__(self, config_path, device="cpu")
                self.watermark_model = None
                self.version = getattr(self.hps, "_version_", "v1")

        self.converter = EvaluationConverter(str(converter / "config.json"))
        self.converter.load_ckpt(str(converter / "checkpoint.pth"))
        self.embeddings = {}

    def _embedding(self, path: Path):
        key = fingerprint(path)
        if key not in self.embeddings:
            vector = self.converter.extract_se(str(path))
            self.embeddings[key] = (tuple(vector.shape), vector.reshape(-1).tolist())
        return self.embeddings[key]

    def render(self, a: Path, b: Path, weight_b: float, text: str, seed: int, output: Path) -> dict:
        import numpy as np
        import torch

        started = time.perf_counter()
        shape_a, vector_a = self._embedding(a)
        shape_b, vector_b = self._embedding(b)
        if shape_a != shape_b:
            raise ValueError("Speaker embedding shapes differ.")
        target = torch.tensor(blend_vectors(vector_a, vector_b, weight_b)).reshape(shape_a)
        torch.manual_seed(seed)
        np.random.seed(seed)
        # A complete independent TTS pipeline: V1 English base -> V2 converter.
        # Recompute source conditioning in V2 space, never reuse a V1 embedding.
        source_path = output.with_suffix(".base.wav")
        output.parent.mkdir(parents=True, exist_ok=True)
        try:
            self.base.tts(text, str(source_path), speaker="default", language="English", speed=1.0)
            source = self.converter.extract_se(str(source_path))
            audio = self.converter.convert(str(source_path), source, target, output_path=None)
            metrics = _write_audio(output, audio, self.converter.hps.data.sampling_rate)
        finally:
            source_path.unlink(missing_ok=True)
        return {**metrics, "renderSeconds": time.perf_counter() - started,
                "device": "cpu", "pipeline": "openvoice-v1-english-base-v2-converter-linear-v1"}


def create_engine(engine: str, root: Path):
    if engine == "qwen-mlx":
        return QwenEngine(root)
    if engine == "openvoice-v2":
        return OpenVoiceEngine(root)
    raise ValueError("Unsupported blend engine.")
