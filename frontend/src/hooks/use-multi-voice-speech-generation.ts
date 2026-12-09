import { subtitleSource } from "@/lib/subtitle-script"
import { copySubtitleTiming, hasSubtitleTiming } from "@/lib/subtitle-timing"
import type { DialogueSpeechRecovery } from "@/lib/dialogue-draft"
import { storeSpeechRun, restoreSpeechContext, speechResultId, type PersistContext, type SuccessfulSpeechRun } from "@/lib/speech-session"

import { readGeneratedAudioArchiveMigrationState } from "@/lib/generated-audio-archive-migration"
import { useEffect, useMemo, useRef, useState } from "react"

import { BACKEND_DEFAULT_MODEL_LABEL, CANCELED_GENERATION_MESSAGE } from "@/constants"
import * as api from "@/lib/api"
import {
  buildGeneratedAudioMultiVoiceMetadata,
  buildGeneratedAudioJobTuningMetadata,
} from "@/lib/generated-audio-metadata"
import type { SaveGeneratedAudioInput } from "@/lib/generated-audio-storage"
import type { SpeechJobSegmentDraft } from "@/lib/voice-assignments"
import type {
  GeneratedAudioScriptSnapshot,
  GeneratedResult,
  ModelOption,
  SpeechJob,
  UserTuningPreset,
  VoiceAsset,
  VoiceProvider,
  VoiceTuningValues,
} from "@/types"

export type MultiVoiceGenerationStatus = "idle" | "starting" | "processing" | "success" | "error" | "canceled"

type GenerateMultiVoiceSpeechInput = {
  dialogueId?: string
  backendDefaultModelId: string | null
  canUseProvider: boolean
  defaultVoice: VoiceAsset | null
  models: ModelOption[]
  provider: VoiceProvider | null
  providerId: string | null
  providerKey: string | null
  scriptSnapshot?: GeneratedAudioScriptSnapshot | null
  segmentGapMs?: number | null
  segments: SpeechJobSegmentDraft[]
  selectedModelId: string
  selectedTuningPresetId: string
  selectedUserTuningPreset?: UserTuningPreset | null
  storageLimitBytes: number
  text: string
  tuning: VoiceTuningValues
}

type RegenerateSegmentInput = {
  providerKey: string | null
  segmentId: string
  storageLimitBytes?: number
  voiceId?: string | null
  voiceSettings?: VoiceTuningValues | null
}

type RegenerateVoiceInput = {
  providerKey: string | null
  storageLimitBytes?: number
  voiceId: string
  voiceSettings: VoiceTuningValues
}


type UseMultiVoiceSpeechGenerationOptions = {
  persistGeneratedAudio: (input: SaveGeneratedAudioInput, limitBytes: number) => Promise<GeneratedResult>
}

const POLL_INTERVAL_MS = 1500
const TIMER_INTERVAL_MS = 100
const MULTI_VOICE_LABEL = "Multi-Voice"

export function useMultiVoiceSpeechGeneration({ persistGeneratedAudio }: UseMultiVoiceSpeechGenerationOptions) {
  const [job, setJob] = useState<SpeechJob | null>(null)
  const [unreconciledRecovery, setUnreconciledRecovery] = useState<DialogueSpeechRecovery | null>(null)
  const [successfulRun, setSuccessfulRun] = useState<SuccessfulSpeechRun | null>(null)
  const [activeContext, setActiveContext] = useState<PersistContext | null>(null)
  const [status, setStatus] = useState<MultiVoiceGenerationStatus>("idle")
  const [error, setError] = useState<string | null>(null)
  const [generationElapsedMs, setGenerationElapsedMs] = useState<number | null>(null)
  const runIdRef = useRef(0)
  const busyRef = useRef(false)
  const mountedRef = useRef(true)
  const activeJobIdRef = useRef<string | null>(null)
  const generationStartedAtEpochRef = useRef<number | null>(null)
  const generationStartedAtRef = useRef<number | null>(null)
  const lastPersistContextRef = useRef<PersistContext | null>(null)

  const recovery = useMemo(() => (unreconciledRecovery ?? {
      active: status !== "starting" && job && (job.status !== "success" || (job.status === "success" && (!successfulRun || speechResultId(job) !== speechResultId(successfulRun.job))))
        ? storeSpeechRun(job.id, activeContext) : null,
      successful: successfulRun ? storeSpeechRun(successfulRun.job.id, successfulRun.context) : null,
      resultId: successfulRun?.resultId ?? null,
    } satisfies DialogueSpeechRecovery), [unreconciledRecovery, status, job, successfulRun, activeContext])

  const isGenerating = status === "starting" || status === "processing"
  const canCancel = isGenerating && (job?.status === "pending" || job?.status === "running")
  const resultUrl = successfulRun ? api.speechJobResultUrl(successfulRun.job.id) : null
  const segmentResultUrls = useMemo(() => {
    const playableJob = successfulRun?.job
    if (!playableJob) {
      return {}
    }
    return Object.fromEntries(
      playableJob.segments.map((segment) => [segment.id, api.speechJobSegmentResultUrl(playableJob.id, segment.id)])
    ) as Record<string, string>
  }, [successfulRun])

  useEffect(() => {
    mountedRef.current = true
    return () => {
      mountedRef.current = false
      runIdRef.current += 1
      generationStartedAtRef.current = null
    }
  }, [])

  useEffect(() => {
    if (!isGenerating || generationStartedAtRef.current === null) {
      return
    }
    const intervalId = window.setInterval(() => {
      const startedAt = generationStartedAtRef.current
      if (startedAt !== null) {
        setGenerationElapsedMs(Math.max(0, Math.round(performance.now() - startedAt)))
      }
    }, TIMER_INTERVAL_MS)
    return () => window.clearInterval(intervalId)
  }, [isGenerating])

  async function generateSpeech(input: GenerateMultiVoiceSpeechInput) {
    if (busyRef.current) return null
    if (input.text.trim().length === 0) {
      setStatus("error")
      setError("Enter text first.")
      return null
    }
    if (!input.defaultVoice) {
      setStatus("error")
      setError("Select a default voice first.")
      return null
    }
    if (input.segments.length === 0) {
      setStatus("error")
      setError("Assign at least one voice before multi-voice generation.")
      return null
    }
    if (!input.canUseProvider) {
      setStatus("error")
      setError("Add a provider API key before generating speech.")
      return null
    }

    const runId = startRun()
    const submittedModelId = api.hasModel(input.models, input.selectedModelId) ? input.selectedModelId : null
    const persistContext: PersistContext = {
      generationStartedAt: generationStartedAtEpochRef.current ?? undefined,
      dialogueId: input.dialogueId,
      providerId: input.providerId,
      naturalHandoffs: input.segmentGapMs !== 0,
      backendDefaultModelId: input.backendDefaultModelId,
      defaultVoice: input.defaultVoice,
      modelId: submittedModelId,
      provider: input.provider,
      scriptSnapshot: input.scriptSnapshot ?? null,
      selectedTuningPresetId: input.selectedTuningPresetId,
      selectedUserTuningPreset: input.selectedUserTuningPreset ?? null,
      storageLimitBytes: input.storageLimitBytes,
      tuning: input.tuning,
    }
    lastPersistContextRef.current = persistContext

    try {
      const payload = await api.createSpeechJob({
        defaultVoiceId: input.defaultVoice.id,
        modelId: submittedModelId,
        providerId: input.providerId,
        providerKey: input.providerKey,
        segmentGapMs: input.segmentGapMs,
        segments: input.segments.map((segment) => ({
          assignmentKind: segment.assignmentKind,
          clientSegmentId: segment.clientSegmentId,
          ...copySubtitleTiming(segment),
          text: segment.text,
          voiceId: segment.voiceId,
          voiceSettings: segment.voiceSettings,
        })),
        text: input.text,
        tuning: input.tuning,
      })
      if (!isActiveRun(runId)) {
        return null
      }
      updateJob(payload.job)
      return await handleJobUpdate(payload.job, runId, persistContext)
    } catch (caught) {
      return failActiveRun(runId, caught, "Unable to start multi-voice generation.")
    }
  }

  async function regenerateSegment({
    providerKey,
    segmentId,
    storageLimitBytes,
    voiceId,
    voiceSettings,
  }: RegenerateSegmentInput) {
    if (busyRef.current) return null
    const activeJob = successfulRun?.job
    const persistContext = successfulRun?.context
    if (!activeJob || activeJob.status !== "success") {
      setStatus("error")
      setError("Generate multi-voice speech before regenerating a segment.")
      return null
    }
    if (!persistContext) {
      setStatus("error")
      setError("Multi-voice generation context is unavailable.")
      return null
    }

    const runId = startRun({ clearJob: false })
    const nextPersistContext = {
      ...persistContext,
      generationStartedAt: generationStartedAtEpochRef.current ?? undefined,
      synthesizedSegmentIds: [segmentId],
      storageLimitBytes: storageLimitBytes ?? persistContext.storageLimitBytes,
    }
    lastPersistContextRef.current = nextPersistContext

    try {
      const payload = await api.regenerateSpeechJobSegment(activeJob.id, segmentId, {
        providerKey,
        voiceId,
        voiceSettings,
      })
      if (!isActiveRun(runId)) {
        return null
      }
      updateJob(payload.job)
      return await handleJobUpdate(payload.job, runId, nextPersistContext)
    } catch (caught) {
      return failActiveRun(runId, caught, "Unable to regenerate speech segment.")
    }
  }

  async function regenerateVoiceSegments({
    providerKey,
    storageLimitBytes,
    voiceId,
    voiceSettings,
  }: RegenerateVoiceInput) {
    if (busyRef.current) return null
    const activeJob = successfulRun?.job
    const persistContext = successfulRun?.context
    if (!activeJob || activeJob.status !== "success") {
      setStatus("error")
      setError("Generate multi-voice speech before regenerating segments for a voice.")
      return null
    }
    if (!persistContext) {
      setStatus("error")
      setError("Multi-voice generation context is unavailable.")
      return null
    }

    const runId = startRun({ clearJob: false })
    const nextPersistContext = {
      ...persistContext,
      generationStartedAt: generationStartedAtEpochRef.current ?? undefined,
      synthesizedSegmentIds: activeJob.segments.filter(segment => segment.voiceId === voiceId).map(segment => segment.id),
      storageLimitBytes: storageLimitBytes ?? persistContext.storageLimitBytes,
    }
    lastPersistContextRef.current = nextPersistContext

    try {
      const payload = await api.regenerateSpeechJobVoice(activeJob.id, voiceId, {
        providerKey,
        voiceSettings,
      })
      if (!isActiveRun(runId)) {
        return null
      }
      updateJob(payload.job)
      return await handleJobUpdate(payload.job, runId, nextPersistContext)
    } catch (caught) {
      return failActiveRun(runId, caught, "Unable to regenerate speech segments for voice.")
    }
  }

  async function reviseSpeech(input: {
    defaultVoice: VoiceAsset
    tuning: VoiceTuningValues
    selectedTuningPresetId: string
    selectedUserTuningPreset?: UserTuningPreset | null
    naturalHandoffs?: boolean
    providerKey: string | null
    segments: api.SpeechSegmentReplacement[]
    scriptSnapshot: GeneratedAudioScriptSnapshot
    segmentGapMs?: number | null
    storageLimitBytes: number
  }) {
    if (busyRef.current || !successfulRun) return null
    const runId = startRun({ clearJob: false })
    const context = {
      ...successfulRun.context,
      generationStartedAt: generationStartedAtEpochRef.current ?? undefined,
      synthesizedSegmentIds: input.segments.map(segment => segment.segmentId),
      defaultVoice: input.defaultVoice,
      tuning: { ...input.tuning },
      selectedTuningPresetId: input.selectedTuningPresetId,
      selectedUserTuningPreset: input.selectedUserTuningPreset ?? null,
      naturalHandoffs: input.naturalHandoffs ?? successfulRun.context.naturalHandoffs,
      scriptSnapshot: input.scriptSnapshot,
      storageLimitBytes: input.storageLimitBytes,
    }
    lastPersistContextRef.current = context
    try {
      const payload = await api.createSpeechRevision(successfulRun.job.id, {
        providerKey: input.providerKey, segments: input.segments, segmentGapMs: input.segmentGapMs,
      })
      if (!isActiveRun(runId)) return null
      updateJob(payload.job)
      return await handleJobUpdate(payload.job, runId, context)
    } catch (caught) {
      return failActiveRun(runId, caught, "Unable to revise dialogue.")
    }
  }

  async function handleJobUpdate(jobUpdate: SpeechJob, runId: number, persistContext: PersistContext) {
    if (jobUpdate.status === "success") {
      const elapsedMs = finishGenerationTimer()
      setStatus("processing")
      setError(null)
      return persistSuccessfulJob(jobUpdate, persistContext, elapsedMs)
    }
    if (jobUpdate.status === "canceled") {
      busyRef.current = false
      finishGenerationTimer()
      setStatus("canceled")
      setError(CANCELED_GENERATION_MESSAGE)
      return null
    }
    if (jobUpdate.status === "error" || jobUpdate.status === "interrupted") {
      busyRef.current = false
      finishGenerationTimer()
      setStatus("error")
      setError(jobUpdate.error || "Multi-voice generation failed.")
      return null
    }
    setStatus("processing")
    return pollJob(jobUpdate.id, runId, persistContext)
  }

  async function pollJob(jobId: string, runId: number, persistContext: PersistContext): Promise<GeneratedResult | null> {
    while (isActiveRun(runId)) {
      try {
        const payload = await api.fetchSpeechJob(jobId)
        if (!isActiveRun(runId)) {
          return null
        }
        updateJob(payload.job)
        if (payload.job.status === "success") {
          const elapsedMs = finishGenerationTimer()
          setStatus("processing")
          setError(null)
          return persistSuccessfulJob(payload.job, persistContext, elapsedMs)
        }
        if (payload.job.status === "canceled") {
          busyRef.current = false
          finishGenerationTimer()
          setStatus("canceled")
          setError(CANCELED_GENERATION_MESSAGE)
          return null
        }
        if (payload.job.status === "error" || payload.job.status === "interrupted") {
          busyRef.current = false
          finishGenerationTimer()
          setStatus("error")
          setError(payload.job.error || "Multi-voice generation failed.")
          return null
        }
        setStatus("processing")
      } catch (caught) {
        return failActiveRun(runId, caught, "Unable to poll multi-voice generation.")
      }
      await delay(POLL_INTERVAL_MS)
    }
    return null
  }

  async function resumeGeneration(providerKey: string | null) {
    if (busyRef.current || !job || !["error", "canceled", "interrupted"].includes(job.status)) return null
    const context = activeContext ?? lastPersistContextRef.current
    if (!context) return null
    const savedJobId = job.id
    const runId = startRun({ clearJob: false })
    lastPersistContextRef.current = context
    try {
      const payload = await api.resumeSpeechJob(savedJobId, providerKey)
      if (!isActiveRun(runId)) return null
      updateJob(payload.job)
      return await handleJobUpdate(payload.job, runId, context)
    } catch (caught) {
      return failActiveRun(runId, caught, "Unable to resume generation.")
    }
  }

  async function cancelGeneration() {
    const activeJobId = activeJobIdRef.current
    const activeRunId = runIdRef.current
    if (!activeJobId || !canCancel) {
      return
    }
    try {
      const payload = await api.cancelSpeechJob(activeJobId)
      if (!isActiveRun(activeRunId)) {
        return
      }
      runIdRef.current = activeRunId + 1
      updateJob(payload.job)
      const elapsedMs = finishGenerationTimer()
      if (payload.job.status === "success") {
        setStatus("processing")
        setError(null)
        const persistContext = lastPersistContextRef.current
        return persistContext ? persistSuccessfulJob(payload.job, persistContext, elapsedMs) : null
      }
      if (payload.job.status === "error") {
        busyRef.current = false
        setStatus("error")
        setError(payload.job.error || "Multi-voice generation failed.")
        return
      }
      setStatus("canceled")
      busyRef.current = false
      setError(CANCELED_GENERATION_MESSAGE)
    } catch (caught) {
      if (!isActiveRun(activeRunId)) {
        return
      }
      setError(caught instanceof Error ? caught.message : "Unable to cancel multi-voice generation.")
    }
  }

  function resetGeneration() {
    setUnreconciledRecovery(null)
    busyRef.current = false
    runIdRef.current += 1
    updateJob(null)
    setSuccessfulRun(null)
    clearGenerationTimer()
    setStatus("idle")
    setError(null)
  }

  async function restoreRecovery(recovery: DialogueSpeechRecovery, providers: VoiceProvider[], archivedItems: GeneratedResult[]) {
    const runId = startRun()
    setUnreconciledRecovery(recovery)
    setSuccessfulRun(null)
    let restoredResult: GeneratedResult | null = null
    try {
      let deletionHistoryAvailable = true
      const { clearedIds } = await readGeneratedAudioArchiveMigrationState().catch(() => {
        deletionHistoryAvailable = false
        return { clearedIds: new Set<string>() }
      })
      if (!isActiveRun(runId)) return null
      if (recovery.successful) {
        const { job: restored } = await api.fetchSpeechJob(recovery.successful.jobId)
        if (!isActiveRun(runId)) return null
        if (restored.status !== "success") throw new Error("The previous recording is unavailable. Generate all rows to make a new recording.")
        if (clearedIds.has(speechResultId(restored)) || (recovery.resultId && clearedIds.has(recovery.resultId))) {
          recovery = { ...recovery, successful: null, resultId: null,
            active: recovery.active?.jobId === restored.id ? null : recovery.active }
          setUnreconciledRecovery(recovery)
        } else {
          const context = restoreSpeechContext(recovery.successful.context, providers)
          restoredResult = archivedItems.find(item => item.id === speechResultId(restored))
            ?? archivedItems.find(item => item.id === recovery.resultId) ?? null
          setSuccessfulRun({ job: restored, context, resultId: restoredResult?.id })
          lastPersistContextRef.current = context
          updateJob(restored)
          if (!recovery.active) setUnreconciledRecovery(null)
          if (!restoredResult && !recovery.active) {
            if (!deletionHistoryAvailable) throw new Error("The recording was found, but archive deletion history is unavailable. Automatic archive saving is paused.")
            return await persistSuccessfulJob(restored, context, null)
          }
        }
      }
      if (recovery.active) {
        const { job: restored } = await api.fetchSpeechJob(recovery.active.jobId)
        if (!isActiveRun(runId)) return null
        if (restored.status === "success" && clearedIds.has(speechResultId(restored))) {
          setUnreconciledRecovery(null)
          finishGenerationTimer()
          busyRef.current = false
          setStatus(restoredResult ? "success" : "idle")
          return restoredResult
        }
        const context = restoreSpeechContext(recovery.active.context, providers)
        startGenerationTimer(context.generationStartedAt ?? Date.parse(restored.createdAt))
        lastPersistContextRef.current = context
        updateJob(restored)
        setUnreconciledRecovery(null)
        const existing = archivedItems.find(item => item.id === speechResultId(restored))
        if (restored.status === "success" && existing) {
          setSuccessfulRun({ job: restored, context, resultId: existing.id })
          finishGenerationTimer()
          busyRef.current = false
          setStatus("success")
          return existing
        }
        if (restored.status === "success" && !deletionHistoryAvailable) throw new Error("The recording was found, but archive deletion history is unavailable. Automatic archive saving is paused.")
        return await handleJobUpdate(restored, runId, context)
      }
      finishGenerationTimer()
      busyRef.current = false
      setUnreconciledRecovery(null)
      setStatus(recovery.successful ? "success" : "idle")
      return restoredResult
    } catch (caught) {
      return failActiveRun(runId, caught, "The saved generation could not be restored. Your dialogue edits are preserved.")
    }
  }

  async function persistSuccessfulJob(jobUpdate: SpeechJob, persistContext: PersistContext, elapsedMs: number | null) {
    const runId = runIdRef.current
    try {
      const response = await fetch(api.speechJobResultUrl(jobUpdate.id))
      if (!response.ok) {
        throw new Error(await response.text() || `Request failed with status ${response.status}.`)
      }
      const blob = await response.blob()
      if (!isActiveRun(runId)) return null
      const createdAt = jobUpdate.updatedAt
      const input: SaveGeneratedAudioInput = {
        id: speechResultId(jobUpdate),
        appVoiceId: persistContext.defaultVoice.id,
        blob,
        cacheState: "multi-voice",
        characterCount: sumCharacters(jobUpdate),
        contentType: blob.type || response.headers.get("Content-Type") || "audio/mpeg",
        createdAt,
        generationElapsedMs: elapsedMs,
        modelId: persistContext.modelId || persistContext.backendDefaultModelId || BACKEND_DEFAULT_MODEL_LABEL,
        multiVoiceMetadata: buildGeneratedAudioMultiVoiceMetadata(jobUpdate, persistContext.provider, persistContext.synthesizedSegmentIds),
        requestId: null,
        scriptSnapshot: refreshScriptSnapshotFromJob(persistContext.scriptSnapshot, jobUpdate),
        tuningMetadata: buildGeneratedAudioJobTuningMetadata(jobUpdate, {
          provider: persistContext.provider,
          selectedPresetId: persistContext.selectedTuningPresetId,
          tuning: persistContext.tuning,
          userPreset: persistContext.selectedUserTuningPreset,
        }),
        voiceId: persistContext.defaultVoice.id,
        voiceName: MULTI_VOICE_LABEL,
      }
      const result = await persistGeneratedAudio(input, persistContext.storageLimitBytes)
      if (!isActiveRun(runId)) return null
      setSuccessfulRun({ job: jobUpdate, context: { ...persistContext, scriptSnapshot: input.scriptSnapshot ?? null }, resultId: result.id })
      setStatus("success")
      return result
    } catch (caught) {
      if (!isActiveRun(runId)) return null
      setStatus("error")
      setError(caught instanceof Error ? caught.message : "Unable to save multi-voice generated audio.")
      return null
    } finally {
      if (isActiveRun(runId)) busyRef.current = false
    }
  }

  function startRun({ clearJob = true }: { clearJob?: boolean } = {}) {
    setUnreconciledRecovery(null)
    busyRef.current = true
    const runId = runIdRef.current + 1
    runIdRef.current = runId
    setStatus("starting")
    setError(null)
    if (clearJob) {
      updateJob(null)
    }
    startGenerationTimer()
    return runId
  }

  function failActiveRun(runId: number, caught: unknown, fallback: string) {
    if (!isActiveRun(runId)) {
      return null
    }
    finishGenerationTimer()
    busyRef.current = false
    setStatus("error")
    setError(caught instanceof Error ? caught.message : fallback)
    return null
  }

  function isActiveRun(runId: number) {
    return mountedRef.current && runIdRef.current === runId
  }

  function updateJob(nextJob: SpeechJob | null) {
    activeJobIdRef.current = nextJob?.id ?? null
    setJob(nextJob)
    setActiveContext(lastPersistContextRef.current)
  }

  function startGenerationTimer(startedAt = Date.now()) {
    const timestamp = Number.isFinite(startedAt) ? startedAt : Date.now()
    const elapsed = Math.max(0, Date.now() - timestamp)
    generationStartedAtEpochRef.current = timestamp
    generationStartedAtRef.current = performance.now() - elapsed
    setGenerationElapsedMs(elapsed)
  }

  function finishGenerationTimer() {
    const elapsedMs = currentGenerationElapsedMs()
    setGenerationElapsedMs(elapsedMs)
    generationStartedAtRef.current = null
    return elapsedMs
  }

  function currentGenerationElapsedMs() {
    const startedAt = generationStartedAtRef.current
    if (startedAt === null) {
      return generationElapsedMs
    }
    return Math.max(0, Math.round(performance.now() - startedAt))
  }

  function clearGenerationTimer() {
    generationStartedAtEpochRef.current = null
    generationStartedAtRef.current = null
    setGenerationElapsedMs(null)
  }

  return {
    jobDialogueId: activeContext?.dialogueId ?? null,
    restoreRecovery,
    recovery,
    successfulRun,
    reviseSpeech,
    canCancel,
    canResume: !isGenerating && Boolean(job && ["error", "canceled", "interrupted"].includes(job.status) && activeContext),
    resumeGeneration,
    cancelGeneration,
    error,
    generateSpeech,
    generationElapsedMs,
    isGenerating,
    job,
    regenerateSegment,
    regenerateVoiceSegments,
    resetGeneration,
    resultUrl,
    segmentResultUrls,
    status,
  }
}

function sumCharacters(job: SpeechJob) {
  return job.segments.reduce((total, segment) => total + (segment.characterCount ?? segment.text.length), 0)
}

export function refreshScriptSnapshotFromJob(
  scriptSnapshot: GeneratedAudioScriptSnapshot | null,
  job: SpeechJob
): GeneratedAudioScriptSnapshot | null {
  if (!scriptSnapshot) {
    return null
  }

  const segmentsById = new Map(job.segments.map((segment) => [segment.id, segment]))
  if (scriptSnapshot.mode === "range") {
    return {
      ...scriptSnapshot,
      assignments: scriptSnapshot.assignments.map((assignment) => {
        const segment = segmentsById.get(assignment.id)
        return segment
          ? {
              ...assignment,
              voiceId: segment.voiceId,
              voiceName: segment.voiceName,
            }
          : assignment
      }),
    }
  }

  const dialogueBlocks = scriptSnapshot.dialogueBlocks.map((block) => {
    const segment = segmentsById.get(block.id)
    return segment
      ? { ...block, text: segment.text.trim(), voiceId: segment.voiceId, voiceName: segment.voiceName,
          voiceSettings: segment.voiceSettings ? { ...segment.voiceSettings } : null }
      : block
  })
  const speakerLabels = [...new Set(dialogueBlocks.flatMap(block => block.speakerLabel ? [block.speakerLabel] : []))]
  return {
    ...scriptSnapshot,
    text: dialogueBlocks.some(hasSubtitleTiming) ? subtitleSource(dialogueBlocks) : job.segments.map(segment => segment.text).join(""),
    segmentGapMs: job.segmentGapMs,
    dialogueBlocks,
    // A partial revision can leave one speaker with multiple recorded voices.
    // Each block retains its actual voice; never claim a single mapping in that case.
    speakerMappings: speakerLabels.map(speakerLabel => {
      const voices = new Set(dialogueBlocks.filter(block => block.speakerLabel === speakerLabel).map(block => block.voiceId))
      return { speakerLabel, voiceId: voices.size === 1 ? [...voices][0] : null }
    }),
  }
}

function delay(ms: number) {
  return new Promise((resolve) => window.setTimeout(resolve, ms))
}
