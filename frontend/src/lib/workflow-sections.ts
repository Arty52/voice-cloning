import {
  Archive,
  AudioLines,
  CircleAlert,
  CircleCheck,
  CircleDashed,
  Compass,
  FileAudio,
  KeyRound,
  Loader2,
  MessageSquareText,
  Sparkles,
  Wand2,
  type LucideIcon,
} from "lucide-react"

import type { AsyncStatus, ProviderKeySource, RequestStatus } from "@/types"
import type { GeneratedAudioMutation } from "@/hooks/use-generated-audio-library"
import type { SampleProcessingStatus } from "@/hooks/use-sample-processing"
import type { TranscriptWorkflowStatus } from "@/hooks/use-transcript-workflow"

export type WorkflowSectionId = "overview" | "prepare" | "transcript" | "voices" | "lab" | "generate" | "archive" | "provider"

export type WorkflowSectionGroup = "features" | "workflow"

export type WorkflowSection = {
  description: string
  group: WorkflowSectionGroup
  hash: `#${WorkflowSectionId}`
  icon: LucideIcon
  id: WorkflowSectionId
  label: string
  optional: boolean
  overviewBadgeLabel: string | null
  stepLabel: string
}

export type WorkflowSectionStatusTone = "attention" | "busy" | "error" | "neutral" | "success"

export type WorkflowSectionStatus = {
  icon: LucideIcon
  label: string
  tone: WorkflowSectionStatusTone
}

export type WorkflowSectionStatusInput = {
  canUseProvider: boolean
  generatedAudioCount: number
  generatedAudioMutation: GeneratedAudioMutation | null
  generatedAudioStatus: AsyncStatus
  generatedAudioStorageError: string | null
  keySource: ProviderKeySource
  processingEnabledOperationCount: number
  processingOptionsError: string | null
  processingOptionsStatus: AsyncStatus
  processingStatus: SampleProcessingStatus
  providerError: string | null
  providerStatus: AsyncStatus
  selectedVoiceId: string
  speechError: string | null
  speechStatus: RequestStatus
  transcriptError: string | null
  transcriptStatus: TranscriptWorkflowStatus
  transcriptUnavailableReason: string | null
  voiceError: string | null
  voiceStatus: AsyncStatus
}

export const DEFAULT_WORKFLOW_SECTION_ID: WorkflowSectionId = "overview"

export const WORKFLOW_SECTIONS: WorkflowSection[] = [
  {
    description: "Choose a voice, generate a short preview, and manage local setup from one workspace.",
    group: "workflow",
    hash: "#overview",
    icon: Compass,
    id: "overview",
    label: "Overview",
    optional: false,
    overviewBadgeLabel: "Start",
    stepLabel: "Start",
  },
  {
    description: "Choose whether to add a ready voice sample or process source audio first.",
    group: "workflow",
    hash: "#prepare",
    icon: Wand2,
    id: "prepare",
    label: "Prepare Audio",
    optional: true,
    overviewBadgeLabel: "0",
    stepLabel: "0",
  },
  {
    description: "Select, preview, tune, rename, and manage local voice samples.",
    group: "workflow",
    hash: "#voices",
    icon: FileAudio,
    id: "voices",
    label: "Voices",
    optional: false,
    overviewBadgeLabel: "1",
    stepLabel: "1",
  },
  {
    description: "Shape, blend, and save reusable voices.",
    group: "workflow", hash: "#lab", icon: AudioLines, id: "lab", label: "Voice Lab", optional: true, overviewBadgeLabel: null, stepLabel: "Optional",
  },
  {
    description: "Enter text, assign voices, and generate speech with contextual overrides.",
    group: "workflow",
    hash: "#generate",
    icon: Sparkles,
    id: "generate",
    label: "Generate Speech",
    optional: false,
    overviewBadgeLabel: "2",
    stepLabel: "2",
  },
  {
    description: "Review browser-local generated speech history.",
    group: "workflow",
    hash: "#archive",
    icon: Archive,
    id: "archive",
    label: "Generated Audio",
    optional: true,
    overviewBadgeLabel: null,
    stepLabel: "Optional",
  },
  {
    description: "Manage provider keys, models, cost, and quota.",
    group: "workflow",
    hash: "#provider",
    icon: KeyRound,
    id: "provider",
    label: "Provider & Usage",
    optional: false,
    overviewBadgeLabel: "Config",
    stepLabel: "Config",
  },
  {
    description: "Transcribe complete audio, name speakers, correct dialogue, export text, and save selected voices.",
    group: "features",
    hash: "#transcript",
    icon: MessageSquareText,
    id: "transcript",
    label: "Transcript",
    optional: false,
    overviewBadgeLabel: null,
    stepLabel: "Feature",
  },
]

export function workflowSectionIdFromHash(hash: string): WorkflowSectionId {
  const normalizedHash = hash.trim().toLowerCase()
  const section = WORKFLOW_SECTIONS.find((candidate) => candidate.hash === normalizedHash)
  return section?.id ?? DEFAULT_WORKFLOW_SECTION_ID
}

export function workflowSectionHash(sectionId: WorkflowSectionId) {
  return `#${sectionId}` as const
}

export function buildWorkflowSectionStatuses(input: WorkflowSectionStatusInput): Record<WorkflowSectionId, WorkflowSectionStatus> {
  return {
    archive: archiveStatus(input),
    lab: neutralStatus("Create A Voice"),
    generate: generateStatus(input),
    overview: overviewStatus(),
    prepare: prepareStatus(input),
    provider: providerStatus(input),
    transcript: transcriptStatus(input),
    voices: voicesStatus(input),
  }
}

function transcriptStatus(input: WorkflowSectionStatusInput): WorkflowSectionStatus {
  if (input.transcriptStatus === "restoring") {
    return busyStatus("Restoring")
  }
  if (input.transcriptStatus === "starting") {
    return busyStatus("Starting")
  }
  if (input.transcriptStatus === "processing") {
    return busyStatus("Processing")
  }
  if (input.transcriptStatus === "error" || input.transcriptError !== null) {
    return errorStatus("Error")
  }
  if (input.transcriptStatus === "success") {
    return successStatus("Ready")
  }
  if (input.transcriptUnavailableReason !== null) {
    return attentionStatus("Unavailable")
  }
  if (input.processingOptionsStatus === "idle" || input.processingOptionsStatus === "loading") {
    return busyStatus("Loading")
  }
  return neutralStatus("Available")
}

function overviewStatus(): WorkflowSectionStatus {
  return neutralStatus("Start Here")
}

function prepareStatus(input: WorkflowSectionStatusInput): WorkflowSectionStatus {
  if (input.processingStatus === "starting" || input.processingStatus === "processing") {
    return busyStatus("Processing")
  }
  if (
    input.processingStatus === "error" ||
    input.processingOptionsStatus === "error" ||
    input.processingOptionsError !== null
  ) {
    return errorStatus("Error")
  }
  if (input.processingOptionsStatus === "idle" || input.processingOptionsStatus === "loading") {
    return busyStatus("Loading")
  }
  return neutralStatus("Optional")
}

function voicesStatus(input: WorkflowSectionStatusInput): WorkflowSectionStatus {
  if (input.voiceStatus === "idle" || input.voiceStatus === "loading") {
    return busyStatus("Loading")
  }
  if (input.voiceStatus === "error" || input.voiceError !== null) {
    return errorStatus("Error")
  }
  if (!input.selectedVoiceId) {
    return attentionStatus("Select Voice")
  }
  return successStatus("Ready")
}

function generateStatus(input: WorkflowSectionStatusInput): WorkflowSectionStatus {
  if (input.speechStatus === "generating") {
    return busyStatus("Generating")
  }
  if (input.speechStatus === "error") {
    return errorStatus("Error")
  }
  if (!input.canUseProvider) {
    return attentionStatus("Needs Key")
  }
  if (!input.selectedVoiceId) {
    return attentionStatus("Needs Voice")
  }
  return successStatus("Ready")
}

function archiveStatus(input: WorkflowSectionStatusInput): WorkflowSectionStatus {
  if (input.generatedAudioStatus === "error" || input.generatedAudioStorageError !== null) {
    return errorStatus("Error")
  }
  if (input.generatedAudioMutation) {
    return busyStatus("Updating")
  }
  if (input.generatedAudioStatus === "idle" || input.generatedAudioStatus === "loading") {
    return busyStatus("Loading")
  }
  if (input.generatedAudioCount > 0) {
    return successStatus(`${input.generatedAudioCount} Saved`)
  }
  return neutralStatus("Optional")
}

function providerStatus(input: WorkflowSectionStatusInput): WorkflowSectionStatus {
  if (input.providerStatus === "idle" || input.providerStatus === "loading") {
    return busyStatus("Loading")
  }
  if (input.keySource === "missing") {
    return attentionStatus("Needs Key")
  }
  if (input.providerStatus === "error" || input.providerError !== null) {
    return attentionStatus("Limited")
  }
  return successStatus("Ready")
}

function attentionStatus(label: string): WorkflowSectionStatus {
  return { icon: CircleAlert, label, tone: "attention" }
}

function busyStatus(label: string): WorkflowSectionStatus {
  return { icon: Loader2, label, tone: "busy" }
}

function errorStatus(label: string): WorkflowSectionStatus {
  return { icon: CircleAlert, label, tone: "error" }
}

function neutralStatus(label: string): WorkflowSectionStatus {
  return { icon: CircleDashed, label, tone: "neutral" }
}

function successStatus(label: string): WorkflowSectionStatus {
  return { icon: CircleCheck, label, tone: "success" }
}
