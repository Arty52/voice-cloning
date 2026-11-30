"""Transport validation for the private native worker."""
import base64
import binascii
import hashlib
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .catalog import QWEN
from .dsp import DspSettings

MAX_SOURCE_BYTES = 10 * 1024 * 1024
MAX_REQUEST_BYTES = 90 * 1024 * 1024


class SourceAudio(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    audio: str = Field(min_length=1, max_length=89 * 1024 * 1024)

    def decode(self, max_bytes=MAX_SOURCE_BYTES) -> bytes:
        if len(self.audio) > 4 * ((max_bytes + 2) // 3):
            raise ValueError("Source audio exceeds the worker size limit.")
        try:
            content = base64.b64decode(self.audio, validate=True)
        except (ValueError, binascii.Error) as exc:
            raise ValueError("Invalid source encoding.") from exc
        if not content or len(content) > max_bytes:
            raise ValueError("Source audio exceeds the worker size limit.")
        if hashlib.sha256(content).hexdigest() != self.sha256:
            raise ValueError("Source fingerprint does not match the uploaded audio.")
        return content


class SynthesisRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)
    modelRevision: Literal[QWEN.revision] = QWEN.revision
    operation: Literal["synthesize"] = "synthesize"
    text: str = Field(min_length=1, max_length=5000)
    sources: tuple[SourceAudio, ...] = Field(min_length=1, max_length=2)
    weightB: float = Field(default=0, ge=0, le=1)
    seed: int = Field(default=42, ge=0, le=2**31 - 1)

    @field_validator("text")
    @classmethod
    def clean_text(cls, text):
        if not text.strip():
            raise ValueError("Text is required.")
        return text.strip()


class ProcessRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    operation: Literal["process"]
    audio: SourceAudio
    settings: DspSettings


def request_fingerprint(options: BaseModel) -> str:
    # Audio content was validated against these hashes before admission.
    # Keep large base64 strings out of the canonical metadata serialization.
    return hashlib.sha256(options.model_dump_json(exclude={
        "sources": {"__all__": {"audio"}}, "audio": {"audio"},
    }).encode()).hexdigest()
