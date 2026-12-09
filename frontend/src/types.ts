import type { VoiceDefinition } from "@/lib/voice-definition"
import type { FormEvent } from "react"

export type RequestStatus = "idle" | "generating" | "success" | "error" | "canceled"
export type AsyncStatus = "idle" | "loading" | "success" | "error"
export type RecorderStatus = "idle" | "starting" | "recording" | "stopping" | "recorded" | "error"
export type VoiceSampleInputMode = "upload" | "record"
export type VoiceSampleMode = "excerpt" | "sourceWindow"
export type VoicePresetId = "standardNarration" | "animatedDialogue"
export type ProviderKeySource = "browser" | "server" | "missing"
export type SampleProcessingOperationId = "prepareVoice" | "isolateVoice" | "trimSilence" | "separateSpeakers" | "transcribe"
export type SampleProcessingPresetId =
  | "fast"
  | "balanced"
  | "clean"
  | "maxIsolation"
  | "trimLight"
  | "trimBalanced"
  | "trimAggressive"
export type SampleProcessingSourcePreference = "original" | "active"
export type SampleProcessingJobStatus = "pending" | "running" | "success" | "error" | "canceled" | "interrupted"
export type SampleProcessingStepStatus = "pending" | "running" | "success" | "error" | "canceled"
export type SampleProcessingWorkflowMode = "single" | "stack"
export type SpeechJobStatus = "pending" | "running" | "success" | "error" | "canceled" | "interrupted"
export type SpeechSegmentStatus = "pending" | "running" | "success" | "error" | "canceled"
export type SpeechSegmentAssignmentKind = "assigned" | "default"

export type VoiceProvider = {
  id: string
  label: string
  serverKeyConfigured: boolean
  manageKeyUrl: string
  docsUrl: string
  links: ProviderLink[]
  sample: ProviderSampleMetadata
  tuning: ProviderTuningMetadata
}

export type ProviderLink = {
  label: string
  href: string
}

export type ProviderTuningValue = string | number | boolean

export type ProviderSampleMetadata = {
  maxSelectedSourceAudioBytes: number
  maxWindowSeconds: number
  maxSourceUploadBytes: number
  maxUploadBytes: number
  recommendedMinSeconds: number
  recommendedMaxSeconds: number
  targetSampleRateHz: number
}

export type ProviderTuningOption = {
  label: string
  value: ProviderTuningValue
}

export type ProviderTuningControl = {
  id: string
  label: string
  description: string
  type: "slider" | "toggle" | "select"
  defaultValue: ProviderTuningValue
  min?: number
  max?: number
  step?: number
  options?: ProviderTuningOption[]
  capability?: string
}

export type ProviderTuningPreset = {
  id: string
  label: string
  description: string
  voicePresetId?: VoicePresetId
  values: VoiceTuningValues
}

export type UserTuningPreset = {
  id: string
  name: string
  providerId: string
  voicePresetId: VoicePresetId | null
  settings: VoiceTuningValues
  createdAt: string
  updatedAt: string
}

export type UserTuningPresetSnapshot = Pick<UserTuningPreset, "id" | "name" | "providerId" | "voicePresetId" | "settings">

export type ProviderTuningMetadata = {
  controls: ProviderTuningControl[]
  presets: ProviderTuningPreset[]
  defaultValues: VoiceTuningValues
}

export type ProvidersResponse = {
  defaultProviderId: string
  providers: VoiceProvider[]
  voicePresets: VoicePreset[]
}

export type VoicePreset = {
  id: VoicePresetId
  label: string
  description: string
}

export type CloudRetention = "normal" | "prefer" | "never"

export type VoiceAsset = {
  cloudRetention?: CloudRetention
  voiceDefinition?: VoiceDefinition | null
  id: string
  name: string
  filePath: string
  contentType: string
  sha256: string
  source: "default" | "upload"
  createdAt: string
  sampleMode: VoiceSampleMode
  windowStartSeconds: number | null
  windowDurationSeconds: number | null
  sourceFilePath: string | null
  sourceContentType: string | null
  sourceSha256: string | null
  voicePresetId: VoicePresetId
  voiceSettingsByProvider: Record<string, VoiceTuningValues>
  processingSteps: VoiceProcessingStep[]
}

export type VoicesResponse = {
  defaultVoiceId: string
  voices: VoiceAsset[]
}

export type VoiceProcessingStep = {
  id: string
  label: string
  operationId: SampleProcessingOperationId
  createdAt: string
  sourceSha256: string
  resultSha256: string
  engine: string | null
  processingPresetId?: SampleProcessingPresetId
  processingPresetLabel?: string | null
  speakerId?: string
  speakerLabel?: string | null
}

export type SampleProcessingOperation = {
  id: SampleProcessingOperationId
  label: string
  description: string
  enabled: boolean
  processingPresets: SampleProcessingPreset[]
  defaultProcessingPresetId: SampleProcessingPresetId | null
}

export type SampleProcessingPreset = {
  id: SampleProcessingPresetId
  label: string
  description: string
}

export type SampleProcessingOptionsResponse = {
  engine: string | null
  operations: SampleProcessingOperation[]
  recommendedWorkflowOrder: SampleProcessingOperationId[]
}

export type SampleProcessingMediaSourceChapter = {
  id: string
  title: string
  startSeconds: number
  endSeconds: number
  durationSeconds: number
}

export type SampleProcessingMediaKind = "audio" | "video"

export type SampleProcessingMediaSourceAudioStream = {
  index: number
  codecName: string | null
  sampleRateHz: number | null
  channels: number | null
  channelLayout: string | null
  language: string | null
  title: string | null
}

export type SampleProcessingMediaSource = {
  id: string
  filename: string
  contentType: string
  mediaKind: SampleProcessingMediaKind
  sizeBytes: number
  sha256: string
  durationSeconds: number | null
  sampleRateHz: number | null
  audioStreams: SampleProcessingMediaSourceAudioStream[]
  selectedAudioStream: SampleProcessingMediaSourceAudioStream | null
  selectedAudioStreamIndex: number | null
  chapters: SampleProcessingMediaSourceChapter[]
  warnings: string[]
}

export type SampleProcessingMediaSourceResponse = {
  source: SampleProcessingMediaSource
}

export type SampleProcessingAudioResult = {
  path?: string
  filename: string
  contentType: string
  sha256: string
}

export type SpeakerTranscriptWord = {
  id: string
  text: string
  startSeconds: number
  endSeconds: number
}

export type SpeakerTranscriptItem = {
  id: string
  text: string
  startSeconds: number
  endSeconds: number
  speakerId: string | null
  words?: SpeakerTranscriptWord[]
}

export type SpeakerSeparationSpeaker = {
  id: string
  label: string
  assignedName: string | null
  transcriptItemIds: string[]
  result: SampleProcessingAudioResult | null
}

export type SpeakerSeparationTranscript = {
  items: SpeakerTranscriptItem[]
}

export type SpeakerSeparationResult = {
  kind: "speakerSeparation" | "transcript"
  metadata?: TranscriptionMetadata
  speakers: SpeakerSeparationSpeaker[]
  transcript: SpeakerSeparationTranscript
}

export type PreparedSampleCandidate = {
  candidateId: string
  rank: number
  score: number
  speakerId: string
  speakerLabel: string
  sourceWindow: {
    startSeconds: number
    endSeconds: number
    durationSeconds: number
  }
  durationSeconds: number
  sampleRateHz: number
  contentType: string
  sha256: string
  warnings: string[]
  result: SampleProcessingAudioResult
}

export type PreparedSamplesResult = {
  kind: "preparedSamples"
  warnings: string[]
  candidates: PreparedSampleCandidate[]
}

export type SampleProcessingResult = SampleProcessingAudioResult | SpeakerSeparationResult | PreparedSamplesResult

export type SampleProcessingJobStep = {
  id: string
  operationId: SampleProcessingOperationId
  operationLabel: string
  status: SampleProcessingStepStatus
  engine: string | null
  processingPresetId: SampleProcessingPresetId | null
  processingPresetLabel: string | null
  startedAt: string | null
  completedAt: string | null
  error: string | null
  sourceSha256: string | null
  resultSha256: string | null
}

export type SampleProcessingDurationRange = {
  minSeconds: number
  maxSeconds: number
}

export type SampleProcessingSourceRange = {
  startSeconds: number
  endSeconds: number
  durationSeconds: number
  label: string | null
}

export type SampleProcessingSourceSelection = {
  sourceMediaId: string
  ranges: SampleProcessingSourceRange[]
}

export type SampleProcessingProgressPhase = {
  id: string
  label: string
  status: SampleProcessingStepStatus
  startedAt: string | null
  completedAt: string | null
  error: string | null
  detail: string | null
}

export type TranscriptionOptions = {
  engineId: string
  language: string
  detectSpeakers: boolean
}

export type TranscriptionStage = { status: "running" | "success" | "error"; elapsedSeconds?: number }
export type TranscriptionMetadata = {
  engine?: string
  model?: string
  revision?: string
  device?: string
  language?: string
  asr_seconds?: number
  total_seconds?: number
  diarizationDevice?: string | null
  speakerDetectionRequested?: boolean
  speakerDetectionSucceeded?: boolean
  warnings?: string[]
  stages?: Record<string, TranscriptionStage>
}

export type TranscriptionEngine = {
  id: string
  label: string
  model: string
  device: string
  languages: string[]
  ready: boolean
  unavailableReason: string | null
}

export type TranscriptionEnginesResponse = {
  defaultEngineId: string
  engines: TranscriptionEngine[]
  nativeDiarizationReady: boolean
}

export type SampleProcessingJob = {
  transcriptionOptions?: TranscriptionOptions | null
  transcriptionProgress?: Record<string, TranscriptionStage> | null
  id: string
  operationId: SampleProcessingOperationId
  operationLabel: string
  status: SampleProcessingJobStatus
  processingPresetId: SampleProcessingPresetId | null
  processingPresetLabel: string | null
  sourceName: string
  sourceFilename?: string | null
  sourceContentType?: string | null
  sourceSha256: string
  sourceSizeBytes?: number | null
  sourcePreference: SampleProcessingSourcePreference
  engine: string | null
  workflowMode: SampleProcessingWorkflowMode
  steps: SampleProcessingJobStep[]
  activeStepId: string | null
  estimatedDurationRangeSeconds?: SampleProcessingDurationRange | null
  progressPhases?: SampleProcessingProgressPhase[]
  activeProgressPhaseId?: string | null
  sourceSelection?: SampleProcessingSourceSelection | null
  createdAt: string
  updatedAt: string
  error: string | null
  result: SampleProcessingResult | null
}

export type SampleProcessingJobResponse = {
  job: SampleProcessingJob
}

export type SpeechJobSegment = {
  providerId?: string | null
  modelId?: string | null
  voiceDefinition?: VoiceDefinition | null
  startTimeMs?: number | null
  endTimeMs?: number | null
  id: string
  index: number
  text: string
  voiceId: string
  voiceName: string
  assignmentKind: SpeechSegmentAssignmentKind
  voiceSettings?: VoiceTuningValues | null
  status: SpeechSegmentStatus
  generationCount: number
  characterCount: number | null
  requestId: string | null
  cacheState: string | null
  resultSha256: string | null
  error: string | null
}

export type SpeechJob = {
  phase?: string | null
  errorCode?: string | null
  errorVoiceId?: string | null
  providerId?: string | null
  modelId?: string | null
  id: string
  status: SpeechJobStatus
  text: string
  defaultVoiceId: string
  segmentGapMs: number
  segments: SpeechJobSegment[]
  activeSegmentId: string | null
  resultSha256: string | null
  error: string | null
  createdAt: string
  updatedAt: string
}

export type SpeechJobResponse = {
  job: SpeechJob
}

export type GenerationPendingSegmentStatus = SpeechSegmentStatus

export type GenerationPendingSegment = {
  detail: string | null
  id: string
  index: number
  isActive: boolean
  label: string
  status: GenerationPendingSegmentStatus
  voiceName: string
}

export type GenerationPendingStatus = {
  activeDetail: string | null
  description: string
  elapsedMs: number | null
  meta: string[]
  segments: GenerationPendingSegment[]
  statusLabel: string
  title: string
}

export type SubscriptionResponse = {
  voiceSlotsUsed?: number | null
  voiceLimit?: number | null
  voiceAddEditCounter?: number | null
  maxVoiceAddEdits?: number | null
  canUseInstantVoiceCloning?: boolean | null
  available: boolean
  error: string | null
  tier: string
  status: string
  characterCount: number
  characterLimit: number
  remainingCharacters: number
  canExtendCharacterLimit: boolean
  maxCreditLimitExtension: number | string | null
  nextCharacterCountResetUnix: number | null
}

export type ModelOption = {
  modelId: string
  name: string
  description: string
  canUseStyle: boolean
  canUseSpeakerBoost: boolean
  characterCostMultiplier: number | null
  maxCharactersRequestFreeUser: number | null
  maxCharactersRequestSubscribedUser: number | null
  maximumTextLengthPerRequest: number | null
}

export type ModelsResponse = {
  available: boolean
  error: string | null
  defaultModelId: string
  models: ModelOption[]
}

export type GeneratedResult = {
  id: string
  url: string
  sizeBytes: number
  contentType: string
  cacheState: string
  voiceId: string
  appVoiceId: string
  voiceName: string
  modelId: string
  characterCount: number | null
  requestId: string | null
  createdAt: string
  generatedAt: string
  generationElapsedMs: number | null
  sha256: string | null
  multiVoiceMetadata: GeneratedAudioMultiVoiceMetadata | null
  tuningMetadata: GeneratedAudioTuningMetadata | null
  scriptSnapshot: GeneratedAudioScriptSnapshot | null
}

export type GeneratedAudioTuningMode = "custom" | "default" | "preset" | "userPreset"

export type GeneratedAudioAdjustedSetting = {
  id: string
  label: string
  nominalValue: ProviderTuningValue
  nominalValueLabel: string
  value: ProviderTuningValue
  valueLabel: string
}

export type GeneratedAudioTuningMetadata = {
  voiceDefinition?: VoiceDefinition | null
  adjustedSettings: GeneratedAudioAdjustedSetting[]
  mode: GeneratedAudioTuningMode
  presetId: string | null
  presetLabel: string | null
  providerId: string
  providerLabel: string
  userPreset?: UserTuningPresetSnapshot | null
}

export type GeneratedAudioMultiVoiceSegmentMetadata = {
  providerId?: string | null
  modelId?: string | null
  voiceDefinition?: VoiceDefinition | null
  startTimeMs?: number | null
  endTimeMs?: number | null
  id: string
  index: number
  text: string
  voiceId: string
  voiceName: string
  assignmentKind: SpeechSegmentAssignmentKind
  voiceSettings?: VoiceTuningValues | null
  generationCount: number
  characterCount: number | null
  resultSha256: string | null
}

export type GeneratedAudioMultiVoiceVoiceMetadata = {
  voiceId: string
  voiceName: string
  segmentCount: number
}

export type GeneratedAudioMultiVoiceTuningSummary = {
  id: string
  voiceId: string
  voiceName: string
  adjustedSettings: GeneratedAudioAdjustedSetting[]
}

export type GeneratedAudioMultiVoiceMetadata = {
  synthesizedCharacterCount?: number
  jobId: string
  resultSha256: string | null
  segmentCount: number
  segments: GeneratedAudioMultiVoiceSegmentMetadata[]
  tuningSummaries?: GeneratedAudioMultiVoiceTuningSummary[]
  voices: GeneratedAudioMultiVoiceVoiceMetadata[]
}

export type GeneratedAudioScriptSnapshotMode = "range" | "dialogue"

export type GeneratedAudioScriptSnapshotAssignment = {
  id: string
  start: number
  end: number
  text: string
  sourceText: string
  voiceId: string
  voiceName: string
}

export type GeneratedAudioScriptSnapshotDialogueBlock = {
  startTimeMs?: number | null
  endTimeMs?: number | null
  id: string
  speakerLabel: string | null
  text: string
  voiceId: string | null
  voiceName?: string | null
  voiceSettings?: VoiceTuningValues | null
}

export type GeneratedAudioScriptSnapshotSpeakerMapping = {
  speakerLabel: string
  voiceId: string | null
}

export type GeneratedAudioScriptSnapshot = {
  version: 1
  mode: GeneratedAudioScriptSnapshotMode
  text: string
  sourceVoiceId: string | null
  assignments: GeneratedAudioScriptSnapshotAssignment[]
  dialogueBlocks: GeneratedAudioScriptSnapshotDialogueBlock[]
  speakerMappings: GeneratedAudioScriptSnapshotSpeakerMapping[]
  segmentGapMs: number | null
}

export type ConfirmationState = {
  body: string
  confirmLabel: string
  destructive?: boolean
  onConfirm: () => Promise<void> | void
  title: string
}

export type VoiceTuningValues = Partial<Record<string, ProviderTuningValue>>

export type VoiceTuningSaveRequest = {
  providerId: string | null
  shouldSaveVoicePreset: boolean
  shouldSaveVoiceSettings: boolean
  voice: VoiceAsset
  voicePresetId: VoicePresetId
  voiceSettings: VoiceTuningValues
}

export type RenameSubmitHandler = (event: FormEvent<HTMLFormElement>) => void
