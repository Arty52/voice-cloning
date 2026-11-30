"""Pinned, explicitly prepared model artifacts for the two evaluation pipelines."""
from dataclasses import asdict, dataclass
import json
from pathlib import Path


@dataclass(frozen=True)
class ModelArtifact:
    id: str
    repository: str
    revision: str
    required_files: tuple[str, ...]
    patterns: tuple[str, ...]

    def path(self, root: Path) -> Path:
        return root / "models" / self.id / self.revision


QWEN = ModelArtifact(
    "qwen-mlx", "mlx-community/Qwen3-TTS-12Hz-1.7B-Base-bf16",
    "a6eb4f68e4b056f1215157bb696209bc82a6db48",
    ("model.safetensors", "config.json", "speech_tokenizer/model.safetensors"),
    ("*.json", "*.safetensors", "*.txt", "speech_tokenizer/*"),
)
OPENVOICE = ModelArtifact(
    "openvoice-v2", "myshell-ai/OpenVoiceV2",
    "f36e7edfe1684461a8343844af60babc2efbb727",
    ("converter/config.json", "converter/checkpoint.pth"), ("converter/*",),
)
OPENVOICE_BASE = ModelArtifact(
    "openvoice-base", "myshell-ai/OpenVoice",
    "c70fc8b939bd1d8213994ff7c88e32be39708271",
    ("checkpoints/base_speakers/EN/config.json", "checkpoints/base_speakers/EN/checkpoint.pth"),
    ("checkpoints/base_speakers/EN/*",),
)
WHISPER = ModelArtifact(
    "whisper-base-en", "mlx-community/whisper-base.en-mlx",
    "aa0678c3466ed62c5c6114ec600a0e1f96820089",
    ("config.json", "weights.npz"), ("config.json", "weights.npz"),
)
ENGINE_ARTIFACTS = {"qwen-mlx": (QWEN,), "openvoice-v2": (OPENVOICE, OPENVOICE_BASE)}
OPENVOICE_SOURCE_REVISION = "74a1d147b17a8c3092dd5430504bd83ef6c7eb23"


def artifacts_for(engine: str) -> tuple[ModelArtifact, ...]:
    try:
        return ENGINE_ARTIFACTS[engine]
    except KeyError as exc:
        raise ValueError("Unsupported blend engine.") from exc


def prepared_path(root: Path, artifact: ModelArtifact) -> Path:
    path = artifact.path(root)
    marker = path / ".prepared.json"
    if not marker.is_file() or any(not (path / f).is_file() for f in artifact.required_files):
        raise ValueError(f"Prepare {artifact.id} before evaluation.")
    if json.loads(marker.read_text()).get("revision") != artifact.revision:
        raise ValueError(f"Prepared revision does not match {artifact.id}.")
    return path


def prepare(root: Path, engine: str) -> None:
    # The only network-enabled operation. Adapters always load local directories.
    from huggingface_hub import snapshot_download

    for artifact in ((WHISPER,) if engine == "diagnostics" else artifacts_for(engine)):
        path = artifact.path(root)
        snapshot_download(
            repo_id=artifact.repository, revision=artifact.revision,
            local_dir=path, allow_patterns=list(artifact.patterns),
        )
        if any(not (path / f).is_file() for f in artifact.required_files):
            raise ValueError(f"Incomplete download for {artifact.id}.")
        (path / ".prepared.json").write_text(json.dumps(asdict(artifact), indent=2) + "\n")
