import * as archiveMigration from "@/lib/generated-audio-archive-migration"
import { markGeneratedAudioArchiveCleared } from "@/lib/generated-audio-archive-migration"
import { speechResultId } from "@/lib/speech-session"
import { act, renderHook } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"

import type {
  GeneratedAudioScriptSnapshot,
  GeneratedResult,
  SpeechJob,
  VoiceAsset,
  VoiceProvider,
} from "@/types"

import { refreshScriptSnapshotFromJob, useMultiVoiceSpeechGeneration } from "./use-multi-voice-speech-generation"

type GenerateMultiVoiceSpeechInput = Parameters<
  ReturnType<typeof useMultiVoiceSpeechGeneration>["generateSpeech"]
>[0]

const defaultVoice: VoiceAsset = {
  id: "narrator",
  name: "Narrator",
  filePath: "default/default-voice.mp3",
  contentType: "audio/mpeg",
  sha256: "default-hash",
  source: "default",
  createdAt: "2026-05-28T00:00:00+00:00",
  sampleMode: "excerpt",
  windowStartSeconds: null,
  windowDurationSeconds: null,
  sourceFilePath: null,
  sourceContentType: null,
  sourceSha256: null,
  voicePresetId: "standardNarration",
  voiceSettingsByProvider: {},
  processingSteps: [],
}

const provider: VoiceProvider = {
  id: "elevenlabs",
  label: "ElevenLabs",
  docsUrl: "https://example.test/docs",
  links: [],
  manageKeyUrl: "https://example.test/key",
  sample: {
    maxSelectedSourceAudioBytes: 1024 * 1024 * 1024,
    maxSourceUploadBytes: 1024 * 1024 * 1024,
    maxUploadBytes: 10 * 1024 * 1024,
    maxWindowSeconds: 120,
    recommendedMaxSeconds: 120,
    recommendedMinSeconds: 60,
    targetSampleRateHz: 16000,
  },
  serverKeyConfigured: false,
  tuning: {
    controls: [
      {
        defaultValue: 0.5,
        description: "Controls stability.",
        id: "stability",
        label: "Stability",
        type: "slider",
      },
    ],
    defaultValues: { stability: 0.5 },
    presets: [],
  },
}

const runningJob: SpeechJob = {
  activeSegmentId: "segment-one",
  createdAt: "2026-06-23T00:00:00.000Z",
  defaultVoiceId: "narrator",
  error: null,
  id: "job-1",
  resultSha256: null,
  segmentGapMs: 250,
  segments: [
    {
      assignmentKind: "assigned",
      cacheState: null,
      characterCount: null,
      error: null,
      generationCount: 0,
      id: "segment-one",
      index: 0,
      requestId: null,
      resultSha256: null,
      status: "running",
      text: "Hello ",
      voiceId: "narrator",
      voiceName: "Narrator",
      voiceSettings: { stability: 0.42 },
    },
    {
      assignmentKind: "default",
      cacheState: null,
      characterCount: null,
      error: null,
      generationCount: 0,
      id: "segment-two",
      index: 1,
      requestId: null,
      resultSha256: null,
      status: "pending",
      text: "there.",
      voiceId: "narrator",
      voiceName: "Narrator",
      voiceSettings: { stability: 0.42 },
    },
  ],
  status: "running",
  text: "Hello there.",
  updatedAt: "2026-06-23T00:00:00.000Z",
}

const successJob: SpeechJob = {
  ...runningJob,
  activeSegmentId: null,
  resultSha256: "combined-hash",
  segments: runningJob.segments.map((segment, index) => ({
    ...segment,
    cacheState: index === 0 ? "miss" : "hit",
    characterCount: segment.text.length,
    generationCount: 1,
    requestId: `request-${index + 1}`,
    resultSha256: `segment-${index + 1}-hash`,
    status: "success",
  })),
  status: "success",
  updatedAt: "2026-06-23T00:00:01.000Z",
}

const regeneratedJob: SpeechJob = {
  ...successJob,
  resultSha256: "combined-hash-2",
  segments: successJob.segments.map((segment) =>
    segment.id === "segment-one"
      ? {
          ...segment,
          generationCount: 2,
          resultSha256: "segment-one-hash-2",
          voiceId: "villain",
          voiceName: "Villain",
          voiceSettings: { stability: 0.8 },
        }
      : segment
  ),
  updatedAt: "2026-06-23T00:00:02.000Z",
}

const voiceRegeneratedJob: SpeechJob = {
  ...successJob,
  resultSha256: "combined-hash-voice",
  segments: successJob.segments.map((segment, index) => ({
    ...segment,
    generationCount: 2,
    resultSha256: `voice-segment-${index + 1}-hash`,
    voiceSettings: { stability: 0.86 },
  })),
  updatedAt: "2026-06-23T00:00:03.000Z",
}

const dialogueSuccessJob: SpeechJob = {
  ...successJob,
  id: "dialogue-job",
  resultSha256: "dialogue-combined-hash",
  segments: [
    {
      ...successJob.segments[0],
      id: "dialogue-block-1",
      text: "Hello.",
      voiceId: "narrator",
      voiceName: "Narrator",
      voiceSettings: null,
    },
    {
      ...successJob.segments[1],
      id: "dialogue-block-2",
      text: "\nHi.",
      voiceId: "villain",
      voiceName: "Villain",
      voiceSettings: { stability: 0.8 },
    },
  ],
}

const dialogueRegeneratedJob: SpeechJob = {
  ...dialogueSuccessJob,
  resultSha256: "dialogue-combined-hash-2",
  segments: dialogueSuccessJob.segments.map((segment) =>
    segment.id === "dialogue-block-1"
      ? {
          ...segment,
          generationCount: 2,
          resultSha256: "dialogue-block-1-hash-2",
          voiceId: "villain",
          voiceName: "Villain",
          voiceSettings: { stability: 0.91 },
        }
      : segment
  ),
  updatedAt: "2026-06-23T00:00:04.000Z",
}

const canceledJob: SpeechJob = {
  ...runningJob,
  activeSegmentId: null,
  error: "Speech generation was canceled.",
  segments: runningJob.segments.map((segment) => ({
    ...segment,
    error: segment.status === "success" ? segment.error : "Speech generation was canceled.",
    status: segment.status === "success" ? segment.status : "canceled",
  })),
  status: "canceled",
}

const generatedResult: GeneratedResult = {
  appVoiceId: "narrator",
  cacheState: "multi-voice",
  characterCount: 12,
  contentType: "audio/mpeg",
  createdAt: "2026-06-23T00:00:02.000Z",
  generatedAt: "Jun 23, 2026",
  generationElapsedMs: 10,
  id: "generated-1",
  modelId: "eleven_flash_v2_5",
  multiVoiceMetadata: null,
  requestId: null,
  sha256: "generated-1-hash",
  sizeBytes: 12,
  tuningMetadata: null,
  scriptSnapshot: null,
  url: "blob:generated-1",
  voiceId: "narrator",
  voiceName: "Multi-Voice",
}

const rangeScriptSnapshot: GeneratedAudioScriptSnapshot = {
  version: 1,
  mode: "range",
  text: "Hello there.",
  sourceVoiceId: "narrator",
  assignments: [
    {
      id: "assignment-1",
      start: 0,
      end: 6,
      text: "Hello ",
      sourceText: "Hello there.",
      voiceId: "narrator",
      voiceName: "Narrator",
    },
  ],
  dialogueBlocks: [],
  speakerMappings: [],
  segmentGapMs: 0,
}

const rangeRegenerationScriptSnapshot: GeneratedAudioScriptSnapshot = {
  ...rangeScriptSnapshot,
  assignments: [
    {
      ...rangeScriptSnapshot.assignments[0],
      id: "segment-one",
    },
  ],
}

const dialogueScriptSnapshot: GeneratedAudioScriptSnapshot = {
  version: 1,
  mode: "dialogue",
  text: "Narrator: Hello.\nVillain: Hi.",
  sourceVoiceId: "narrator",
  assignments: [],
  dialogueBlocks: [
    {
      id: "dialogue-block-1",
      speakerLabel: "Narrator",
      text: "Hello.",
      voiceId: null,
      voiceName: null,
      voiceSettings: null,
    },
    {
      id: "dialogue-block-2",
      speakerLabel: "Villain",
      text: "Hi.",
      voiceId: "villain",
      voiceName: "Villain",
      voiceSettings: { stability: 0.8 },
    },
  ],
  speakerMappings: [
    { speakerLabel: "Narrator", voiceId: "narrator" },
    { speakerLabel: "Villain", voiceId: "villain" },
  ],
  segmentGapMs: null,
}

function generationInput(overrides: Partial<GenerateMultiVoiceSpeechInput> = {}) {
  return {
    backendDefaultModelId: "eleven_multilingual_v2",
    canUseProvider: true,
    defaultVoice,
    models: [
      {
        canUseSpeakerBoost: true,
        canUseStyle: true,
        characterCostMultiplier: 1,
        description: "Fast model.",
        maxCharactersRequestFreeUser: 5000,
        maxCharactersRequestSubscribedUser: 5000,
        maximumTextLengthPerRequest: 5000,
        modelId: "eleven_flash_v2_5",
        name: "Flash",
      },
    ],
    provider,
    providerId: "elevenlabs",
    providerKey: "browser-secret",
    segments: [
      {
        assignmentId: "segment-one",
        assignmentKind: "assigned" as const,
        clientSegmentId: "segment-one",
        end: 6,
        start: 0,
        text: "Hello ",
        voiceId: "narrator",
        voiceName: "Narrator",
        voiceSettings: { stability: 0.42 },
      },
      {
        assignmentId: null,
        assignmentKind: "default" as const,
        clientSegmentId: "segment-two",
        end: 12,
        start: 6,
        text: "there.",
        voiceId: "narrator",
        voiceName: "Narrator",
        voiceSettings: { stability: 0.42 },
      },
    ],
    selectedModelId: "eleven_flash_v2_5",
    selectedTuningPresetId: "custom",
    storageLimitBytes: 100,
    text: "Hello there.",
    tuning: { stability: 0.42 },
    ...overrides,
  }
}

function okJson(payload: unknown, status = 200) {
  return Promise.resolve(
    new Response(JSON.stringify(payload), {
      status,
      headers: { "Content-Type": "application/json" },
    })
  )
}

function okAudio(content = "combined") {
  return Promise.resolve(
    new Response(new Blob([content], { type: "audio/mpeg" }), {
      status: 200,
      headers: { "Content-Type": "audio/mpeg" },
    })
  )
}

describe("useMultiVoiceSpeechGeneration", () => {
  afterEach(() => {
    vi.useRealTimers()
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
  })

  it("keeps recovery references stable across unrelated rerenders", () => {
    const persistGeneratedAudio = vi.fn(async () => generatedResult)
    const { result, rerender } = renderHook(() => useMultiVoiceSpeechGeneration({ persistGeneratedAudio }))
    const recovery = result.current.recovery
    rerender()
    expect(result.current.recovery).toBe(recovery)
  })

  it("restores a successful recording without synthesis or another archive save", async () => {
    vi.stubGlobal("fetch", vi.fn((input: RequestInfo | URL) => String(input).endsWith("/result") ? okAudio() : okJson({ job: dialogueSuccessJob })))
    const persistGeneratedAudio = vi.fn(async () => generatedResult)
    const first = renderHook(() => useMultiVoiceSpeechGeneration({ persistGeneratedAudio }))
    await act(async () => { await first.result.current.generateSpeech(generationInput({ dialogueId: "script", scriptSnapshot: dialogueScriptSnapshot })) })
    const recovery = first.result.current.recovery
    expect(JSON.stringify(recovery)).not.toContain("browser-secret")
    expect(JSON.stringify(recovery)).not.toContain("serverKeyConfigured")
    first.unmount()
    vi.mocked(fetch).mockClear()
    persistGeneratedAudio.mockClear()
    const next = renderHook(() => useMultiVoiceSpeechGeneration({ persistGeneratedAudio }))
    await act(async () => { expect(await next.result.current.restoreRecovery(recovery, [provider], [generatedResult])).toEqual(generatedResult) })
    expect(vi.mocked(fetch).mock.calls).toEqual([["/api/speech/jobs/dialogue-job", undefined]])
    expect(persistGeneratedAudio).not.toHaveBeenCalled()
    expect(next.result.current.successfulRun?.job.id).toBe("dialogue-job")
  })

  it.each([true, false])("reconciles a temporary result ID against the stable archive ID (already saved=%s)", async (alreadySaved) => {
    vi.stubGlobal("fetch", vi.fn((input: RequestInfo | URL) => String(input).endsWith("/result") ? okAudio() : okJson({ job: dialogueSuccessJob })))
    const saved = { ...generatedResult, id: speechResultId(dialogueSuccessJob) }
    const persistGeneratedAudio = vi.fn(async () => ({ ...generatedResult, id: "temporary-result" }))
    const first = renderHook(() => useMultiVoiceSpeechGeneration({ persistGeneratedAudio }))
    await act(async () => { await first.result.current.generateSpeech(generationInput({ dialogueId: "script", scriptSnapshot: dialogueScriptSnapshot, segmentGapMs: undefined })) })
    const recovery = first.result.current.recovery
    expect(recovery.successful?.context.naturalHandoffs).toBe(true)
    first.unmount()
    vi.mocked(fetch).mockClear()
    persistGeneratedAudio.mockClear().mockResolvedValue(saved)
    const next = renderHook(() => useMultiVoiceSpeechGeneration({ persistGeneratedAudio }))
    await act(async () => { expect(await next.result.current.restoreRecovery(recovery, [provider], alreadySaved ? [saved] : [])).toEqual(saved) })
    expect(next.result.current.successfulRun?.resultId).toBe(saved.id)
    expect(next.result.current.successfulRun?.context.naturalHandoffs).toBe(true)
    expect(persistGeneratedAudio).toHaveBeenCalledTimes(alreadySaved ? 0 : 1)
    expect(vi.mocked(fetch).mock.calls.every(([, init]) => !init?.method || init.method === "GET")).toBe(true)
  })

  it.each(["successful", "active"])("retains all recovery pointers when reconnecting the %s job fails", async (failedReference) => {
    vi.stubGlobal("fetch", vi.fn((input: RequestInfo | URL) => String(input).endsWith("/result") ? okAudio() : okJson({ job: dialogueSuccessJob })))
    const persistGeneratedAudio = vi.fn(async () => generatedResult)
    const first = renderHook(() => useMultiVoiceSpeechGeneration({ persistGeneratedAudio }))
    await act(async () => { await first.result.current.generateSpeech(generationInput({ dialogueId: "script", scriptSnapshot: dialogueScriptSnapshot })) })
    const recovery = { ...first.result.current.recovery, active: { ...first.result.current.recovery.successful!, jobId: "active-job" } }
    first.unmount()
    vi.mocked(fetch).mockImplementation(async (input: RequestInfo | URL) => {
      if (failedReference === "successful" || String(input).includes("active-job")) throw new Error("Backend unavailable")
      return okJson({ job: dialogueSuccessJob })
    })
    const second = renderHook(() => useMultiVoiceSpeechGeneration({ persistGeneratedAudio }))
    await act(async () => { await second.result.current.restoreRecovery(recovery, [provider], [generatedResult]) })
    expect(second.result.current.status).toBe("error")
    expect(second.result.current.recovery).toEqual(recovery)
    const savedAgain = second.result.current.recovery
    second.unmount()
    vi.mocked(fetch).mockClear().mockImplementation(async (input: RequestInfo | URL) => String(input).endsWith("/result") ? okAudio() : okJson({ job: String(input).includes("active-job") ? { ...dialogueRegeneratedJob, id: "active-job" } : dialogueSuccessJob }))
    const third = renderHook(() => useMultiVoiceSpeechGeneration({ persistGeneratedAudio }))
    await act(async () => { await third.result.current.restoreRecovery(savedAgain, [provider], [generatedResult]) })
    expect(third.result.current.successfulRun?.job.id).toBe("active-job")
    expect(third.result.current.recovery.active).toBeNull()
    expect(vi.mocked(fetch).mock.calls.every(([, init]) => !init?.method || init.method === "GET")).toBe(true)
  })

  it.each(["error", "canceled", "interrupted"] as const)("retains reconciled %s jobs for explicit resume", async (status) => {
    vi.stubGlobal("fetch", vi.fn((input: RequestInfo | URL) => String(input).endsWith("/result") ? okAudio() : okJson({ job: dialogueSuccessJob })))
    const persistGeneratedAudio = vi.fn(async () => generatedResult)
    const first = renderHook(() => useMultiVoiceSpeechGeneration({ persistGeneratedAudio }))
    await act(async () => { await first.result.current.generateSpeech(generationInput({ dialogueId: "script", scriptSnapshot: dialogueScriptSnapshot })) })
    const active = first.result.current.recovery.successful!
    first.unmount()
    vi.mocked(fetch).mockImplementation(async () => okJson({ job: { ...dialogueSuccessJob, status } }))
    const next = renderHook(() => useMultiVoiceSpeechGeneration({ persistGeneratedAudio }))
    await act(async () => { await next.result.current.restoreRecovery({ active, successful: null, resultId: null }, [provider], []) })
    expect(next.result.current.jobDialogueId).toBe("script")
    expect(next.result.current.recovery.active?.jobId).toBe(active.jobId)
    expect(next.result.current.error).toBeTruthy()
    const saved = next.result.current.recovery
    next.unmount()
    vi.mocked(fetch).mockClear()
    const reopened = renderHook(() => useMultiVoiceSpeechGeneration({ persistGeneratedAudio }))
    await act(async () => { await reopened.result.current.restoreRecovery(saved, [provider], []) })
    expect(fetch).toHaveBeenCalledOnce()
    expect(reopened.result.current.status).toBe(status === "canceled" ? "canceled" : "error")
  })

  it.each(["successful", "active"] as const)("does not recreate explicitly deleted %s recordings", async (reference) => {
    const deletedJob = { ...dialogueSuccessJob, id: `deleted-${reference}` }
    const saved = { ...generatedResult, id: speechResultId(deletedJob) }
    vi.stubGlobal("fetch", vi.fn((input: RequestInfo | URL) => String(input).endsWith("/result") ? okAudio() : okJson({ job: deletedJob })))
    const persistGeneratedAudio = vi.fn(async () => saved)
    const first = renderHook(() => useMultiVoiceSpeechGeneration({ persistGeneratedAudio }))
    await act(async () => { await first.result.current.generateSpeech(generationInput({ dialogueId: "script", scriptSnapshot: dialogueScriptSnapshot })) })
    const run = first.result.current.recovery.successful!
    first.unmount()
    await markGeneratedAudioArchiveCleared([saved.id])
    persistGeneratedAudio.mockClear()
    vi.mocked(fetch).mockClear()
    const reopened = renderHook(() => useMultiVoiceSpeechGeneration({ persistGeneratedAudio }))
    await act(async () => { await reopened.result.current.restoreRecovery({ successful: reference === "successful" ? run : null,
      active: reference === "active" ? run : null, resultId: reference === "successful" ? saved.id : null }, [provider], []) })
    expect(persistGeneratedAudio).not.toHaveBeenCalled()
    expect(vi.mocked(fetch).mock.calls).toEqual([[`/api/speech/jobs/${deletedJob.id}`, undefined]])
    expect(reopened.result.current.recovery).toEqual({ successful: null, active: null, resultId: null })
    expect(reopened.result.current.resultUrl).toBeNull()
  })

  it("retains a newer take of the same job when archive saving fails", async () => {
    vi.stubGlobal("fetch", vi.fn((input: RequestInfo | URL) => String(input).endsWith("/result") ? okAudio() :
      okJson({ job: String(input).includes("/regenerate") ? dialogueRegeneratedJob : dialogueSuccessJob })))
    const persistGeneratedAudio = vi.fn(async () => generatedResult)
    const { result } = renderHook(() => useMultiVoiceSpeechGeneration({ persistGeneratedAudio }))
    await act(async () => { await result.current.generateSpeech(generationInput({ dialogueId: "script", scriptSnapshot: dialogueScriptSnapshot })) })
    persistGeneratedAudio.mockRejectedValueOnce(new Error("Archive unavailable"))
    await act(async () => { await result.current.regenerateSegment({ providerKey: null, segmentId: "dialogue-block-1" }) })
    expect(result.current.error).toBe("Archive unavailable")
    expect(result.current.recovery.active?.jobId).toBe(dialogueRegeneratedJob.id)
    expect(result.current.recovery.active?.context.synthesizedSegmentIds).toEqual(["dialogue-block-1"])
    expect(result.current.successfulRun?.job.resultSha256).toBe(dialogueSuccessJob.resultSha256)
  })

  it.each([true, false])("reconnects despite unavailable deletion bookkeeping (archived=%s)", async (archived) => {
    vi.stubGlobal("fetch", vi.fn((input: RequestInfo | URL) => String(input).endsWith("/result") ? okAudio() : okJson({ job: dialogueSuccessJob })))
    const persistGeneratedAudio = vi.fn(async () => generatedResult)
    const first = renderHook(() => useMultiVoiceSpeechGeneration({ persistGeneratedAudio }))
    await act(async () => { await first.result.current.generateSpeech(generationInput({ dialogueId: "script", scriptSnapshot: dialogueScriptSnapshot })) })
    const recovery = first.result.current.recovery
    first.unmount()
    vi.spyOn(archiveMigration, "readGeneratedAudioArchiveMigrationState").mockRejectedValue(new Error("IndexedDB unavailable"))
    vi.mocked(fetch).mockClear()
    persistGeneratedAudio.mockClear()
    const reopened = renderHook(() => useMultiVoiceSpeechGeneration({ persistGeneratedAudio }))
    await act(async () => { await reopened.result.current.restoreRecovery(recovery, [provider], archived ? [generatedResult] : []) })
    expect(reopened.result.current.successfulRun?.job.id).toBe(dialogueSuccessJob.id)
    expect(fetch).toHaveBeenCalledWith("/api/speech/jobs/dialogue-job", undefined)
    expect(persistGeneratedAudio).not.toHaveBeenCalled()
    expect(reopened.result.current.status).toBe(archived ? "success" : "error")
    if (!archived) expect(reopened.result.current.error).toContain("deletion history is unavailable")
  })

  it("reconnects to an accepted job and archives its completed result without resubmission", async () => {
    const clock = vi.spyOn(Date, "now").mockReturnValue(1000)
    vi.stubGlobal("fetch", vi.fn((input: RequestInfo | URL) => String(input).endsWith("/result") ? okAudio() : okJson({ job: dialogueSuccessJob })))
    const persistGeneratedAudio = vi.fn<(input: import("@/lib/generated-audio-storage").SaveGeneratedAudioInput) => Promise<GeneratedResult>>().mockResolvedValue(generatedResult)
    const first = renderHook(() => useMultiVoiceSpeechGeneration({ persistGeneratedAudio }))
    await act(async () => { await first.result.current.generateSpeech(generationInput({ dialogueId: "script", scriptSnapshot: dialogueScriptSnapshot })) })
    const active = first.result.current.recovery.successful!
    expect(active.context.generationStartedAt).toBe(1000)
    clock.mockReturnValue(6500)
    first.unmount()
    vi.mocked(fetch).mockClear()
    persistGeneratedAudio.mockClear()
    const next = renderHook(() => useMultiVoiceSpeechGeneration({ persistGeneratedAudio }))
    await act(async () => { await next.result.current.restoreRecovery({ active, successful: null, resultId: null }, [provider], []) })
    expect(vi.mocked(fetch).mock.calls.every(([, init]) => !init?.method || init.method === "GET")).toBe(true)
    expect(persistGeneratedAudio).toHaveBeenCalledTimes(1)
    expect(persistGeneratedAudio.mock.calls[0][0].generationElapsedMs).toBeGreaterThanOrEqual(5500)
    expect(next.result.current.status).toBe("success")
  })

  it("uses a stable archive ID and skips a completed save after an uncertain refresh", async () => {
    vi.stubGlobal("fetch", vi.fn((input: RequestInfo | URL) => String(input).endsWith("/result") ? okAudio() : okJson({ job: dialogueSuccessJob })))
    const saved = { ...generatedResult, id: speechResultId(dialogueSuccessJob) }
    const persistGeneratedAudio = vi.fn(async () => saved)
    const first = renderHook(() => useMultiVoiceSpeechGeneration({ persistGeneratedAudio }))
    await act(async () => { await first.result.current.generateSpeech(generationInput({ dialogueId: "script", scriptSnapshot: dialogueScriptSnapshot })) })
    expect(persistGeneratedAudio).toHaveBeenCalledWith(expect.objectContaining({ id: saved.id, createdAt: dialogueSuccessJob.updatedAt }), 100)
    const active = first.result.current.recovery.successful!
    first.unmount()
    persistGeneratedAudio.mockClear()
    const next = renderHook(() => useMultiVoiceSpeechGeneration({ persistGeneratedAudio }))
    await act(async () => { await next.result.current.restoreRecovery({ active, successful: null, resultId: null }, [provider], [saved]) })
    expect(persistGeneratedAudio).not.toHaveBeenCalled()
    expect(next.result.current.successfulRun?.resultId).toBe(saved.id)
  })

  it("snapshots generated text and spacing instead of unrelated draft changes", () => {
    const job = { ...dialogueSuccessJob, segmentGapMs: 0, segments: dialogueSuccessJob.segments.map((segment, index) => index === 0 ? { ...segment, text: "Updated audio." } : segment) }
    const snapshot = refreshScriptSnapshotFromJob(dialogueScriptSnapshot, job)!
    expect(snapshot.text).toBe("Updated audio.\nHi.")
    expect(snapshot.dialogueBlocks.map(block => block.text)).toEqual(["Updated audio.", "Hi."])
    expect(snapshot.segmentGapMs).toBe(0)
  })

  it("snapshots actual speaker mappings, including mixed voices after a partial revision", () => {
    const snapshot = refreshScriptSnapshotFromJob(dialogueScriptSnapshot, dialogueRegeneratedJob)!
    expect(snapshot.speakerMappings).toContainEqual({ speakerLabel: "Narrator", voiceId: "villain" })
    const sharedSpeaker = { ...dialogueScriptSnapshot, dialogueBlocks: dialogueScriptSnapshot.dialogueBlocks.map(block => ({ ...block, speakerLabel: "Same Speaker" })) }
    const mixed = refreshScriptSnapshotFromJob(sharedSpeaker, dialogueSuccessJob)!
    expect(mixed.speakerMappings).toEqual([{ speakerLabel: "Same Speaker", voiceId: null }])
    expect(mixed.dialogueBlocks.map(block => block.voiceId)).toEqual(["narrator", "villain"])
  })

  it("revises selected rows, rejects overlapping actions, and retains a successful baseline on failure", async () => {
    let failRevision = false
    let release: (() => void) | null = null
    const revised = { ...dialogueRegeneratedJob, id: "revision-job" }
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const path = String(input)
      if (path === "/api/speech/jobs") return okJson({ job: dialogueSuccessJob }, 202)
      if (path.endsWith("/revisions")) {
        if (failRevision) throw new Error("Provider unavailable")
        await new Promise<void>(resolve => { release = resolve })
        return okJson({ job: revised }, 202)
      }
      return okAudio()
    }))
    const persistGeneratedAudio = vi.fn(async () => generatedResult)
    const { result } = renderHook(() => useMultiVoiceSpeechGeneration({ persistGeneratedAudio }))
    await act(async () => { await result.current.generateSpeech(generationInput({ dialogueId: "script", scriptSnapshot: dialogueScriptSnapshot })) })
    const input = { defaultVoice, tuning: { stability: 0.91 }, selectedTuningPresetId: "custom", providerKey: "secret", segments: [{ segmentId: "dialogue-block-1", text: "Changed", voiceId: "villain", voiceSettings: { stability: 0.91 } }], scriptSnapshot: dialogueScriptSnapshot, storageLimitBytes: 100 }
    let pending: Promise<GeneratedResult | null>
    await act(async () => {
      pending = result.current.reviseSpeech(input)
      expect(await result.current.reviseSpeech(input)).toBeNull()
    })
    expect(result.current.segmentResultUrls["dialogue-block-2"]).toContain("dialogue-job")
    await act(async () => { release!(); await pending! })
    expect(result.current.successfulRun?.job.id).toBe("revision-job")
    expect(persistGeneratedAudio).toHaveBeenLastCalledWith(expect.objectContaining({
      characterCount: revised.segments.reduce((sum, segment) => sum + (segment.characterCount ?? segment.text.length), 0),
      multiVoiceMetadata: expect.objectContaining({ synthesizedCharacterCount: revised.segments[0].characterCount }),
    }), 100)
    expect(result.current.successfulRun?.context.naturalHandoffs).toBe(true)
    const request = vi.mocked(fetch).mock.calls.find(([path]) => String(path).endsWith("/revisions"))!
    expect(JSON.parse(request[1]!.body as string)).toEqual({ segments: input.segments })
    failRevision = true
    await act(async () => { await result.current.reviseSpeech(input) })
    expect(result.current.error).toBe("Provider unavailable")
    expect(result.current.successfulRun?.job.id).toBe("revision-job")
    expect(persistGeneratedAudio).toHaveBeenCalledTimes(2)
  })

  it.each([true, false])("records current revision tuning provenance without mislabeling mixed takes (uniform=%s)", async (uniform) => {
    const currentTuning = { stability: 0.91 }
    const currentDefault = { ...defaultVoice, id: "new-default", name: "New Default" }
    const preset = { id: "new-preset", name: "New Preset", providerId: provider.id, voicePresetId: null, settings: currentTuning, createdAt: "now", updatedAt: "now" }
    const revised = { ...dialogueRegeneratedJob, id: "revision-job", segments: dialogueRegeneratedJob.segments.map((segment, index) => uniform || index === 0 ? { ...segment, voiceSettings: currentTuning } : segment) }
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const path = String(input)
      if (path === "/api/speech/jobs") return okJson({ job: dialogueSuccessJob }, 202)
      if (path.endsWith("/revisions")) return okJson({ job: revised }, 202)
      return okAudio()
    }))
    const persistGeneratedAudio = vi.fn(async () => generatedResult)
    const { result } = renderHook(() => useMultiVoiceSpeechGeneration({ persistGeneratedAudio }))
    await act(async () => { await result.current.generateSpeech(generationInput({ dialogueId: "script", scriptSnapshot: dialogueScriptSnapshot })) })
    await act(async () => { await result.current.reviseSpeech({ defaultVoice: currentDefault, tuning: currentTuning, selectedTuningPresetId: preset.id, selectedUserTuningPreset: preset, providerKey: null, segments: [], scriptSnapshot: dialogueScriptSnapshot, storageLimitBytes: 100 }) })
    expect(persistGeneratedAudio).toHaveBeenLastCalledWith(expect.objectContaining({ multiVoiceMetadata: expect.objectContaining({ synthesizedCharacterCount: 0 }) }), 100)
    expect(result.current.recovery.successful?.context.synthesizedSegmentIds).toEqual([])
    expect(result.current.successfulRun?.context.tuning).toEqual(currentTuning)
    expect(result.current.successfulRun?.context.defaultVoice.id).toBe("new-default")
    expect(result.current.successfulRun?.context.selectedUserTuningPreset).toEqual(preset)
    expect(persistGeneratedAudio).toHaveBeenLastCalledWith(expect.objectContaining({
      appVoiceId: "new-default",
      tuningMetadata: expect.objectContaining(uniform ? { mode: "userPreset", presetId: preset.id, userPreset: expect.objectContaining({ name: "New Preset" }) } : { mode: "custom", presetId: null, userPreset: null }),
      multiVoiceMetadata: expect.objectContaining({ segments: expect.arrayContaining([expect.objectContaining({ voiceSettings: currentTuning })]) }),
    }), 100)
  })

  it.each(["fetch", "archive"])("keeps previous playback and editing locked until revision saving completes (%s failure)", async (failure) => {
    let release!: () => void
    const revised = { ...dialogueRegeneratedJob, id: "revision-job" }
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const path = String(input)
      if (path === "/api/speech/jobs") return okJson({ job: dialogueSuccessJob }, 202)
      if (path.endsWith("/revisions")) return okJson({ job: revised }, 202)
      if (path === "/api/speech/jobs/revision-job/result" && failure === "fetch") {
        await new Promise<void>(resolve => { release = resolve })
        throw new Error("Download failed")
      }
      return okAudio()
    }))
    const persistGeneratedAudio = vi.fn(async () => generatedResult)
    const { result } = renderHook(() => useMultiVoiceSpeechGeneration({ persistGeneratedAudio }))
    await act(async () => { await result.current.generateSpeech(generationInput({ dialogueId: "script", scriptSnapshot: dialogueScriptSnapshot })) })
    if (failure === "archive") persistGeneratedAudio.mockImplementationOnce(async () => {
      await new Promise<void>(resolve => { release = resolve })
      throw new Error("Archive failed")
    })
    let pending!: Promise<GeneratedResult | null>
    await act(async () => { pending = result.current.reviseSpeech({ defaultVoice, tuning: { stability: 0.91 }, selectedTuningPresetId: "custom", providerKey: null, segments: [], scriptSnapshot: dialogueScriptSnapshot, storageLimitBytes: 100 }) })
    expect(result.current.job?.id).toBe("revision-job")
    expect(result.current.isGenerating).toBe(true)
    expect(result.current.canCancel).toBe(false)
    expect(result.current.segmentResultUrls["dialogue-block-1"]).toContain("/dialogue-job/")
    await act(async () => { release(); await pending })
    expect(result.current.status).toBe("error")
    expect(result.current.successfulRun?.job.id).toBe("dialogue-job")
    expect(result.current.segmentResultUrls["dialogue-block-1"]).toContain("/dialogue-job/")
    expect(result.current.resultUrl).toBe("/api/speech/jobs/dialogue-job/result")
  })

  it.each(["segment", "voice"])("regenerates the displayed successful recording after a later request fails (%s)", async (kind) => {
    let failCreation = false
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const path = String(input)
      if (path === "/api/speech/jobs") {
        if (failCreation) throw new Error("Creation failed")
        return okJson({ job: successJob }, 202)
      }
      if (path.endsWith("/regenerate")) return okJson({ job: regeneratedJob }, 202)
      return okAudio()
    }))
    const persistGeneratedAudio = vi.fn(async () => generatedResult)
    const { result } = renderHook(() => useMultiVoiceSpeechGeneration({ persistGeneratedAudio }))
    await act(async () => { await result.current.generateSpeech(generationInput()) })
    failCreation = true
    await act(async () => { await result.current.generateSpeech(generationInput({ tuning: { stability: 0.99 } })) })
    expect(result.current.job).toBeNull()
    await act(async () => {
      if (kind === "segment") await result.current.regenerateSegment({ providerKey: null, segmentId: "segment-one" })
      else await result.current.regenerateVoiceSegments({ providerKey: null, voiceId: "narrator", voiceSettings: { stability: 0.8 } })
    })
    expect(result.current.status).toBe("success")
    const request = vi.mocked(fetch).mock.calls.find(([path]) => String(path).endsWith("/regenerate"))!
    expect(String(request[0])).toContain("/api/speech/jobs/job-1/")
    expect(result.current.successfulRun?.context.tuning).toEqual(generationInput().tuning)
  })

  it("creates, polls, and persists a successful multi-voice speech job", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
        const path = String(input)
        if (path === "/api/speech/jobs" && init?.method === "POST") {
          return okJson({ job: runningJob }, 202)
        }
        if (path === "/api/speech/jobs/job-1" && !init) {
          return okJson({ job: successJob })
        }
        if (path === "/api/speech/jobs/job-1/result" && !init) {
          return okAudio("combined")
        }
        return okJson({})
      })
    )
    const persistGeneratedAudio = vi.fn(async () => generatedResult)
    const { result } = renderHook(() => useMultiVoiceSpeechGeneration({ persistGeneratedAudio }))

    await act(async () => {
      await result.current.generateSpeech(generationInput({ scriptSnapshot: rangeScriptSnapshot }))
    })

    expect(result.current.status).toBe("success")
    expect(result.current.job?.status).toBe("success")
    expect(result.current.resultUrl).toBe("/api/speech/jobs/job-1/result")
    expect(result.current.segmentResultUrls).toEqual({
      "segment-one": "/api/speech/jobs/job-1/segments/segment-one/result",
      "segment-two": "/api/speech/jobs/job-1/segments/segment-two/result",
    })
    expect(JSON.parse(vi.mocked(fetch).mock.calls[0][1]?.body as string)).toMatchObject({
      defaultVoiceId: "narrator",
      modelId: "eleven_flash_v2_5",
      providerId: "elevenlabs",
      segments: [
        expect.objectContaining({ clientSegmentId: "segment-one", voiceSettings: { stability: 0.42 } }),
        expect.objectContaining({ clientSegmentId: "segment-two", voiceSettings: { stability: 0.42 } }),
      ],
      text: "Hello there.",
      voiceSettings: { stability: 0.42 },
    })
    expect(JSON.parse(vi.mocked(fetch).mock.calls[0][1]?.body as string)).not.toHaveProperty("segmentGapMs")
    expect(vi.mocked(fetch).mock.calls[0][1]?.headers).toMatchObject({
      "Content-Type": "application/json",
      "X-Voice-Provider-Key": "browser-secret",
    })
    expect(persistGeneratedAudio).toHaveBeenCalledWith(
      expect.objectContaining({
        cacheState: "multi-voice",
        characterCount: 12,
        modelId: "eleven_flash_v2_5",
        multiVoiceMetadata: expect.objectContaining({
          jobId: "job-1",
          resultSha256: "combined-hash",
          segmentCount: 2,
        }),
        scriptSnapshot: rangeScriptSnapshot,
        voiceId: "narrator",
        voiceName: "Multi-Voice",
      }),
      100
    )
  })

  it("detects timing on any archived block and rejects incomplete windows", () => {
    const partial = { ...dialogueScriptSnapshot, dialogueBlocks: dialogueScriptSnapshot.dialogueBlocks.map((block, i) => i === 1 ? { ...block, endTimeMs: 1000 } : block) }
    expect(() => refreshScriptSnapshotFromJob(partial, dialogueSuccessJob)).toThrow("valid start and end")
    const timed = { ...dialogueScriptSnapshot, dialogueBlocks: dialogueScriptSnapshot.dialogueBlocks.map((block, i) => ({ ...block, startTimeMs: 2000 * i, endTimeMs: 2000 * i + 1000 })) }
    expect(refreshScriptSnapshotFromJob(timed, dialogueSuccessJob)?.text).toMatch(/^WEBVTT/)
  })

  it("forwards subtitle windows and keeps them in archived segment metadata", async () => {
    const timedJob = { ...successJob, segments: successJob.segments.map((segment, i) => ({ ...segment, startTimeMs: 2800 + i * 5000, endTimeMs: 7000 + i * 5000 })) }
    vi.stubGlobal("fetch", vi.fn((path: RequestInfo | URL, init?: RequestInit) => {
      if (String(path) === "/api/speech/jobs" && init?.method === "POST") return okJson({ job: timedJob }, 202)
      return okAudio("timed")
    }))
    const persistGeneratedAudio = vi.fn(async () => generatedResult)
    const { result } = renderHook(() => useMultiVoiceSpeechGeneration({ persistGeneratedAudio }))
    const input = generationInput()
    await act(async () => { await result.current.generateSpeech({ ...input, segments: input.segments.map((segment, i) => ({ ...segment, startTimeMs: 2800 + i * 5000, endTimeMs: 7000 + i * 5000 })) }) })
    expect(JSON.parse(vi.mocked(fetch).mock.calls[0][1]?.body as string).segments[0]).toMatchObject({ startTimeMs: 2800, endTimeMs: 7000 })
    expect(persistGeneratedAudio).toHaveBeenCalledWith(expect.objectContaining({ multiVoiceMetadata: expect.objectContaining({ segments: expect.arrayContaining([expect.objectContaining({ startTimeMs: 2800, endTimeMs: 7000 })]) }) }), 100)
  })

  it("forwards an explicit gapless multi-voice speech job option", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
        const path = String(input)
        if (path === "/api/speech/jobs" && init?.method === "POST") {
          return okJson({ job: successJob }, 202)
        }
        if (path === "/api/speech/jobs/job-1/result" && !init) {
          return okAudio("combined")
        }
        return okJson({})
      })
    )
    const persistGeneratedAudio = vi.fn(async () => generatedResult)
    const { result } = renderHook(() => useMultiVoiceSpeechGeneration({ persistGeneratedAudio }))

    await act(async () => {
      await result.current.generateSpeech(generationInput({ segmentGapMs: 0 }))
    })

    expect(JSON.parse(vi.mocked(fetch).mock.calls[0][1]?.body as string)).toMatchObject({
      segmentGapMs: 0,
    })
  })

  it("submits nominal assigned voice speed instead of relying on job-level tuning", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
        const path = String(input)
        if (path === "/api/speech/jobs" && init?.method === "POST") {
          return okJson({ job: successJob }, 202)
        }
        if (path === "/api/speech/jobs/job-1/result" && !init) {
          return okAudio("combined")
        }
        return okJson({})
      })
    )
    const persistGeneratedAudio = vi.fn(async () => generatedResult)
    const { result } = renderHook(() => useMultiVoiceSpeechGeneration({ persistGeneratedAudio }))

    await act(async () => {
      await result.current.generateSpeech(
        generationInput({
          defaultVoice: {
            ...defaultVoice,
            id: "skippy",
            name: "Skippy",
          },
          segments: [
            {
              assignmentId: null,
              assignmentKind: "default",
              clientSegmentId: "segment-skippy",
              end: 14,
              start: 0,
              text: "Skippy opens.",
              voiceId: "skippy",
              voiceName: "Skippy",
              voiceSettings: null,
            },
            {
              assignmentId: "segment-court",
              assignmentKind: "assigned",
              clientSegmentId: "segment-court",
              end: 29,
              start: 14,
              text: "\nCourt replies.",
              voiceId: "court",
              voiceName: "Court",
              voiceSettings: { speed: 1, stability: 0.4, style: 0.35 },
            },
          ],
          text: "Skippy opens.\nCourt replies.",
          tuning: { speed: 1.04, stability: 0.4, style: 0.35 },
        })
      )
    })

    expect(JSON.parse(vi.mocked(fetch).mock.calls[0][1]?.body as string)).toMatchObject({
      defaultVoiceId: "skippy",
      segments: [
        expect.objectContaining({ clientSegmentId: "segment-skippy", voiceSettings: null }),
        expect.objectContaining({
          clientSegmentId: "segment-court",
          voiceSettings: { speed: 1, stability: 0.4, style: 0.35 },
        }),
      ],
      voiceSettings: { speed: 1.04, stability: 0.4, style: 0.35 },
    })
  })

  it("persists dialogue script snapshots with multi-voice speech jobs", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
        const path = String(input)
        if (path === "/api/speech/jobs" && init?.method === "POST") {
          return okJson({ job: dialogueSuccessJob }, 202)
        }
        if (path === "/api/speech/jobs/dialogue-job/result" && !init) {
          return okAudio("combined")
        }
        return okJson({})
      })
    )
    const persistGeneratedAudio = vi.fn(async () => generatedResult)
    const { result } = renderHook(() => useMultiVoiceSpeechGeneration({ persistGeneratedAudio }))

    await act(async () => {
      await result.current.generateSpeech(generationInput({ scriptSnapshot: dialogueScriptSnapshot }))
    })

    expect(persistGeneratedAudio).toHaveBeenCalledWith(
      expect.objectContaining({
        scriptSnapshot: expect.objectContaining({
          text: "Hello.\nHi.", segmentGapMs: 250,
          dialogueBlocks: [expect.objectContaining({ text: "Hello.", voiceId: "narrator" }), expect.objectContaining({ text: "Hi.", voiceId: "villain" })],
        }),
      }),
      100
    )
  })

  it("cancels a running job", async () => {
    vi.useFakeTimers()
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
        const path = String(input)
        if (path === "/api/speech/jobs" && init?.method === "POST") {
          return okJson({ job: runningJob }, 202)
        }
        if (path === "/api/speech/jobs/job-1" && !init) {
          return okJson({ job: runningJob })
        }
        if (path === "/api/speech/jobs/job-1/cancel" && init?.method === "POST") {
          return okJson({ job: canceledJob })
        }
        return okJson({})
      })
    )
    const persistGeneratedAudio = vi.fn(async () => generatedResult)
    const { result } = renderHook(() => useMultiVoiceSpeechGeneration({ persistGeneratedAudio }))

    let pendingGeneration: Promise<GeneratedResult | null> | null = null
    act(() => {
      pendingGeneration = result.current.generateSpeech(generationInput())
    })
    await act(async () => {
      await Promise.resolve()
      await Promise.resolve()
      await Promise.resolve()
    })
    expect(result.current.status).toBe("processing")

    await act(async () => {
      await result.current.cancelGeneration()
    })
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1500)
      await pendingGeneration
    })

    expect(result.current.status).toBe("canceled")
    expect(result.current.job?.status).toBe("canceled")
    expect(persistGeneratedAudio).not.toHaveBeenCalled()
  })

  it("persists a job that completes while cancellation is requested", async () => {
    vi.useFakeTimers()
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
        const path = String(input)
        if (path === "/api/speech/jobs" && init?.method === "POST") {
          return okJson({ job: runningJob }, 202)
        }
        if (path === "/api/speech/jobs/job-1" && !init) {
          return okJson({ job: runningJob })
        }
        if (path === "/api/speech/jobs/job-1/cancel" && init?.method === "POST") {
          return okJson({ job: successJob })
        }
        if (path === "/api/speech/jobs/job-1/result" && !init) {
          return okAudio("combined")
        }
        return okJson({})
      })
    )
    const persistGeneratedAudio = vi.fn(async () => generatedResult)
    const { result } = renderHook(() => useMultiVoiceSpeechGeneration({ persistGeneratedAudio }))

    let pendingGeneration: Promise<GeneratedResult | null> | null = null
    act(() => {
      pendingGeneration = result.current.generateSpeech(generationInput())
    })
    await act(async () => {
      await Promise.resolve()
      await Promise.resolve()
      await Promise.resolve()
    })
    expect(result.current.status).toBe("processing")

    await act(async () => {
      await result.current.cancelGeneration()
    })
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1500)
      await pendingGeneration
    })

    expect(result.current.status).toBe("success")
    expect(result.current.job?.status).toBe("success")
    expect(persistGeneratedAudio).toHaveBeenCalledWith(
      expect.objectContaining({
        cacheState: "multi-voice",
        multiVoiceMetadata: expect.objectContaining({ resultSha256: "combined-hash" }),
      }),
      100
    )
  })

  it("regenerates a segment and persists refreshed combined audio metadata", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
        const path = String(input)
        if (path === "/api/speech/jobs" && init?.method === "POST") {
          return okJson({ job: successJob }, 202)
        }
        if (path === "/api/speech/jobs/job-1/result" && !init) {
          return okAudio("combined")
        }
        if (path === "/api/speech/jobs/job-1/segments/segment-one/regenerate" && init?.method === "POST") {
          return okJson({ job: runningJob }, 202)
        }
        if (path === "/api/speech/jobs/job-1" && !init) {
          return okJson({ job: regeneratedJob })
        }
        return okJson({})
      })
    )
    const persistGeneratedAudio = vi.fn(async () => generatedResult)
    const { result } = renderHook(() => useMultiVoiceSpeechGeneration({ persistGeneratedAudio }))

    await act(async () => {
      await result.current.generateSpeech(generationInput({ scriptSnapshot: rangeRegenerationScriptSnapshot }))
    })
    await act(async () => {
      await result.current.regenerateSegment({
        providerKey: "browser-secret",
        segmentId: "segment-one",
        storageLimitBytes: 80,
        voiceId: "villain",
        voiceSettings: { stability: 0.8 },
      })
    })

    const regenerateCall = vi
      .mocked(fetch)
      .mock.calls.find(([url, init]) => String(url).includes("/regenerate") && init?.method === "POST")
    expect(regenerateCall?.[1]?.headers).toMatchObject({
      "Content-Type": "application/json",
      "X-Voice-Provider-Key": "browser-secret",
    })
    expect(regenerateCall?.[1]?.body).toBe(JSON.stringify({ voiceId: "villain", voiceSettings: { stability: 0.8 } }))
    expect(persistGeneratedAudio).toHaveBeenCalledTimes(2)
    expect(persistGeneratedAudio).toHaveBeenLastCalledWith(
      expect.objectContaining({
        multiVoiceMetadata: expect.objectContaining({
          resultSha256: "combined-hash-2",
          segments: expect.arrayContaining([
            expect.objectContaining({
              generationCount: 2,
              id: "segment-one",
              resultSha256: "segment-one-hash-2",
              voiceId: "villain",
              voiceName: "Villain",
              voiceSettings: { stability: 0.8 },
            }),
          ]),
        }),
        scriptSnapshot: expect.objectContaining({
          assignments: [
            expect.objectContaining({
              id: "segment-one",
              voiceId: "villain",
              voiceName: "Villain",
            }),
          ],
        }),
      }),
      80
    )
  })

  it("regenerates a dialogue segment and persists a refreshed script snapshot", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
        const path = String(input)
        if (path === "/api/speech/jobs" && init?.method === "POST") {
          return okJson({ job: dialogueSuccessJob }, 202)
        }
        if (path === "/api/speech/jobs/dialogue-job/result" && !init) {
          return okAudio("dialogue-combined")
        }
        if (path === "/api/speech/jobs/dialogue-job/segments/dialogue-block-1/regenerate" && init?.method === "POST") {
          return okJson({ job: dialogueRegeneratedJob }, 202)
        }
        return okJson({})
      })
    )
    const persistGeneratedAudio = vi.fn(async () => generatedResult)
    const { result } = renderHook(() => useMultiVoiceSpeechGeneration({ persistGeneratedAudio }))

    await act(async () => {
      await result.current.generateSpeech(
        generationInput({
          scriptSnapshot: dialogueScriptSnapshot,
          segments: [
            {
              assignmentId: "dialogue-block-1",
              assignmentKind: "assigned",
              clientSegmentId: "dialogue-block-1",
              end: 6,
              start: 0,
              text: "Hello.",
              voiceId: "narrator",
              voiceName: "Narrator",
              voiceSettings: null,
            },
            {
              assignmentId: "dialogue-block-2",
              assignmentKind: "assigned",
              clientSegmentId: "dialogue-block-2",
              end: 10,
              start: 6,
              text: "\nHi.",
              voiceId: "villain",
              voiceName: "Villain",
              voiceSettings: { stability: 0.8 },
            },
          ],
          text: "Hello.\nHi.",
        })
      )
    })
    await act(async () => {
      await result.current.regenerateSegment({
        providerKey: "browser-secret",
        segmentId: "dialogue-block-1",
        voiceId: "villain",
        voiceSettings: { stability: 0.91 },
      })
    })

    expect(persistGeneratedAudio).toHaveBeenCalledTimes(2)
    expect(persistGeneratedAudio).toHaveBeenLastCalledWith(
      expect.objectContaining({
        scriptSnapshot: expect.objectContaining({
          dialogueBlocks: expect.arrayContaining([
            expect.objectContaining({
              id: "dialogue-block-1",
              voiceId: "villain",
              voiceName: "Villain",
              voiceSettings: { stability: 0.91 },
            }),
          ]),
        }),
      }),
      100
    )
  })

  it("regenerates all segments for a voice and persists refreshed combined audio metadata", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
        const path = String(input)
        if (path === "/api/speech/jobs" && init?.method === "POST") {
          return okJson({ job: successJob }, 202)
        }
        if (path === "/api/speech/jobs/job-1/result" && !init) {
          return okAudio("combined")
        }
        if (path === "/api/speech/jobs/job-1/voices/narrator/regenerate" && init?.method === "POST") {
          return okJson({ job: runningJob }, 202)
        }
        if (path === "/api/speech/jobs/job-1" && !init) {
          return okJson({ job: voiceRegeneratedJob })
        }
        return okJson({})
      })
    )
    const persistGeneratedAudio = vi.fn(async () => generatedResult)
    const { result } = renderHook(() => useMultiVoiceSpeechGeneration({ persistGeneratedAudio }))

    await act(async () => {
      await result.current.generateSpeech(generationInput())
    })
    await act(async () => {
      await result.current.regenerateVoiceSegments({
        providerKey: "browser-secret",
        storageLimitBytes: 80,
        voiceId: "narrator",
        voiceSettings: { stability: 0.86 },
      })
    })

    const regenerateCall = vi
      .mocked(fetch)
      .mock.calls.find(([url, init]) => String(url).includes("/voices/narrator/regenerate") && init?.method === "POST")
    expect(regenerateCall?.[1]?.headers).toMatchObject({
      "Content-Type": "application/json",
      "X-Voice-Provider-Key": "browser-secret",
    })
    expect(regenerateCall?.[1]?.body).toBe(JSON.stringify({ voiceSettings: { stability: 0.86 } }))
    expect(persistGeneratedAudio).toHaveBeenCalledTimes(2)
    expect(persistGeneratedAudio).toHaveBeenLastCalledWith(
      expect.objectContaining({
        multiVoiceMetadata: expect.objectContaining({
          resultSha256: "combined-hash-voice",
          segments: [
            expect.objectContaining({
              generationCount: 2,
              id: "segment-one",
              resultSha256: "voice-segment-1-hash",
              voiceSettings: { stability: 0.86 },
            }),
            expect.objectContaining({
              generationCount: 2,
              id: "segment-two",
              resultSha256: "voice-segment-2-hash",
              voiceSettings: { stability: 0.86 },
            }),
          ],
        }),
      }),
      80
    )
  })

  it("preserves the previous successful job when segment regeneration fails to start", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
        const path = String(input)
        if (path === "/api/speech/jobs" && init?.method === "POST") {
          return okJson({ job: successJob }, 202)
        }
        if (path === "/api/speech/jobs/job-1/result" && !init) {
          return okAudio("combined")
        }
        if (path === "/api/speech/jobs/job-1/segments/segment-one/regenerate" && init?.method === "POST") {
          return Promise.reject(new Error("Bad provider key."))
        }
        return okJson({})
      })
    )
    const persistGeneratedAudio = vi.fn(async () => generatedResult)
    const { result } = renderHook(() => useMultiVoiceSpeechGeneration({ persistGeneratedAudio }))

    await act(async () => {
      await result.current.generateSpeech(generationInput())
    })
    await act(async () => {
      await result.current.regenerateSegment({
        providerKey: "bad-key",
        segmentId: "segment-one",
        voiceId: "villain",
      })
    })

    expect(result.current.status).toBe("error")
    expect(result.current.error).toBe("Bad provider key.")
    expect(result.current.job?.status).toBe("success")
    expect(result.current.resultUrl).toBe("/api/speech/jobs/job-1/result")
    expect(persistGeneratedAudio).toHaveBeenCalledTimes(1)
  })
})

it("restores a blocked job and resumes with the current key without starting a new job", async () => {
  const blocked = { ...runningJob, status: "error", error: "Verify this voice.", errorCode: "voice_verification_required" }
  vi.stubGlobal("fetch", vi.fn(() => okJson({ job: blocked })))
  const persistGeneratedAudio = vi.fn(async () => generatedResult)
  const first = renderHook(() => useMultiVoiceSpeechGeneration({ persistGeneratedAudio }))
  await act(async () => { await first.result.current.generateSpeech(generationInput({ dialogueId: "script", scriptSnapshot: dialogueScriptSnapshot })) })
  expect(first.result.current.canResume).toBe(true)
  const recovery = first.result.current.recovery
  expect(recovery.active?.jobId).toBe(runningJob.id)
  first.unmount()
  const next = renderHook(() => useMultiVoiceSpeechGeneration({ persistGeneratedAudio }))
  await act(async () => { await next.result.current.restoreRecovery(recovery, [provider], []) })
  expect(next.result.current.canResume).toBe(true)
  vi.mocked(fetch).mockImplementation(input => String(input).endsWith("/result") ? okAudio() : okJson({ job: successJob }))
  vi.mocked(fetch).mockClear()
  await act(async () => { await next.result.current.resumeGeneration("current-key") })
  expect(vi.mocked(fetch).mock.calls[0]).toEqual([`/api/speech/jobs/${runningJob.id}/resume`, {
    method: "POST", headers: { "X-Voice-Provider-Key": "current-key" },
  }])
  expect(next.result.current.status).toBe("success")
  expect(persistGeneratedAudio).toHaveBeenCalledOnce()
})
