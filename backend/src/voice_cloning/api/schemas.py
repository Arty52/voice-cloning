from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class DefaultVoiceRequest(BaseModel):
    voiceId: str


class VoiceUpdateRequest(BaseModel):
    cloudRetention: Literal["normal", "prefer", "never"] | None = None
    name: str | None = None
    providerId: str | None = None
    voicePresetId: str | None = None
    voiceSettings: dict[str, Any] | None = None


class SaveProcessedVoiceRequest(BaseModel):
    name: str
    voicePresetId: str | None = None


class SpeakerNameAssignmentRequest(BaseModel):
    speakerId: str
    name: str | None = None


class SpeakerTranscriptAssignmentRequest(BaseModel):
    itemId: str
    speakerId: str


class UpdateSpeakerAssignmentsRequest(BaseModel):
    speakerNames: list[SpeakerNameAssignmentRequest] = Field(default_factory=list)
    transcriptAssignments: list[SpeakerTranscriptAssignmentRequest] = Field(default_factory=list)


class TranscriptTextUpdateRequest(BaseModel):
    itemId: str
    text: str


class UpdateTranscriptItemsRequest(BaseModel):
    items: list[TranscriptTextUpdateRequest] = Field(min_length=1)


class SaveSpeakerVoiceRequest(BaseModel):
    speakerId: str
    name: str
    voicePresetId: str | None = None


class SaveSpeakerVoicesRequest(BaseModel):
    voices: list[SaveSpeakerVoiceRequest]


class SavePreparedCandidateVoiceRequest(BaseModel):
    candidateId: str
    name: str
    voicePresetId: str | None = None


class SavePreparedCandidateVoicesRequest(BaseModel):
    voices: list[SavePreparedCandidateVoiceRequest]


class SpeechJobSegmentRequest(BaseModel):
    startTimeMs: int | None = Field(default=None, strict=True)
    endTimeMs: int | None = Field(default=None, strict=True)
    clientSegmentId: str | None = None
    text: str
    voiceId: str
    assignmentKind: Literal["assigned", "default"] = "assigned"
    voiceSettings: dict[str, Any] | None = None


class CreateSpeechJobRequest(BaseModel):
    text: str
    defaultVoiceId: str
    providerId: str | None = None
    modelId: str | None = None
    segmentGapMs: int | None = Field(default=None, ge=0)
    voiceSettings: dict[str, Any] | None = None
    segments: list[SpeechJobSegmentRequest] = Field(min_length=1)


class RegenerateSpeechSegmentRequest(BaseModel):
    voiceId: str | None = None
    voiceSettings: dict[str, Any] | None = None


class SpeechSegmentReplacementRequest(BaseModel):
    segmentId: str
    text: str
    voiceId: str
    voiceSettings: dict[str, Any]


class CreateSpeechRevisionRequest(BaseModel):
    segments: list[SpeechSegmentReplacementRequest] = Field(default_factory=list)
    segmentGapMs: int | None = Field(default=None, ge=0)


class RegenerateSpeechVoiceRequest(BaseModel):
    voiceSettings: dict[str, Any]
