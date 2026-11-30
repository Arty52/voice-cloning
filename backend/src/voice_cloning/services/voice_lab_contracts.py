"""Validated feature requests, independent of HTTP routing."""
from typing import Literal

from pydantic import Field, model_validator

from ..voice_recipes import AcousticSettings, RecipeModel

LOCAL_MODEL_ID = "mlx-community/Qwen3-TTS-12Hz-1.7B-Base-bf16"
LOCAL_MODEL_REVISION = "a6eb4f68e4b056f1215157bb696209bc82a6db48"


class PreviewRequest(RecipeModel):
    mode: Literal["shape", "blend", "remix"] = "shape"
    source_voice_id: str = Field(min_length=1, max_length=128)
    second_voice_id: str | None = Field(default=None, min_length=1, max_length=128)
    engine: Literal["qwen-mlx", "elevenlabs"] = "qwen-mlx"
    model_id: str | None = Field(default=None, min_length=1, max_length=255)
    text: str = Field(min_length=1, max_length=1000)
    weight_b: float = Field(default=.5, ge=0, le=1)
    prompt: str = Field(default="", max_length=1000)
    strength: float = Field(default=.5, ge=0, le=1)

    @model_validator(mode="after")
    def coherent_mode(self):
        if not self.text.strip():
            raise ValueError("Preview text is required.")
        if self.mode == "blend" and (not self.second_voice_id or self.source_voice_id == self.second_voice_id or self.engine != "qwen-mlx"):
            raise ValueError("Choose two different sources and the local engine for blending.")
        if self.mode != "blend" and self.second_voice_id is not None:
            raise ValueError("A second source belongs to blending only.")
        if self.mode == "remix" and (self.engine != "elevenlabs" or len(self.prompt.strip()) < 5 or len(self.text.strip()) < 100):
            raise ValueError("Remixing requires ElevenLabs, a prompt of at least 5 characters, and at least 100 characters of preview text.")
        return self


class SaveRecipeRequest(RecipeModel):
    name: str = Field(min_length=1, max_length=255)
    candidate_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    expected_fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")
    acoustics: AcousticSettings = Field(default_factory=AcousticSettings)
