"""Versioned, immutable synthesis definitions. Audio previews are not clone inputs."""
from __future__ import annotations

import hashlib
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic.alias_generators import to_camel


class RecipeModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True,
                              alias_generator=to_camel, allow_inf_nan=False)


class AcousticSettings(RecipeModel):
    pitch_semitones: float = Field(default=0, ge=-6, le=6)
    formant_semitones: float = Field(default=0, ge=-3, le=3)
    brightness_db: float = Field(default=0, ge=-6, le=6)
    pace: float = Field(default=1, ge=.75, le=1.25)

    @property
    def bypass(self) -> bool:
        return self == AcousticSettings()


class RecipeSource(RecipeModel):
    voice_id: str = Field(min_length=1, max_length=128, pattern=r"^[a-zA-Z0-9_-]+$")
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class ProviderBinding(RecipeModel):
    voice_id: str = Field(min_length=1, max_length=255, pattern=r"^[a-zA-Z0-9_-]+$")
    # A one-way provider account/key namespace, never a provider key.
    account_fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")


class VoiceDefinition(RecipeModel):
    schema_version: Literal[1] = 1
    kind: Literal["shape", "blend", "remix"]
    engine: Literal["qwen-mlx", "elevenlabs"]
    model_id: str = Field(min_length=1, max_length=255)
    model_revision: str = Field(min_length=1, max_length=128)
    sources: tuple[RecipeSource, ...] = Field(min_length=1, max_length=2)
    weight_b: float = Field(default=0, ge=0, le=1)
    acoustics: AcousticSettings = Field(default_factory=AcousticSettings)
    dsp_revision: Literal["signalsmith-1.3.2-v1"] = "signalsmith-1.3.2-v1"
    provider_binding: ProviderBinding | None = None
    remix_prompt: str | None = Field(default=None, min_length=1, max_length=1000)

    @model_validator(mode="after")
    def validate_identity(self) -> VoiceDefinition:
        if len({s.voice_id for s in self.sources}) != len(self.sources):
            raise ValueError("Choose two different source voices.")
        if self.kind == "blend":
            if len(self.sources) != 2 or self.engine != "qwen-mlx":
                raise ValueError("Blends require two sources and the local Qwen engine.")
        elif len(self.sources) != 1 or self.weight_b != 0:
            raise ValueError("Shaped and remixed voices require one source and no blend weight.")
        if self.kind == "remix":
            if self.engine != "elevenlabs" or self.provider_binding is None or not self.remix_prompt:
                raise ValueError("Remixes require a promoted ElevenLabs voice and its prompt.")
        elif self.provider_binding is not None or self.remix_prompt is not None:
            raise ValueError("Provider bindings and prompts belong to remixed voices.")
        return self

    def payload(self) -> dict:
        return self.model_dump(mode="json", by_alias=True)

    @property
    def fingerprint(self) -> str:
        return hashlib.sha256(self.model_dump_json(by_alias=True).encode()).hexdigest()
