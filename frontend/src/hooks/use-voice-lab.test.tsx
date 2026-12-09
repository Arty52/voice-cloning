import { act, cleanup, renderHook, waitFor } from "@testing-library/react"
import { beforeEach, afterEach, expect, it, vi } from "vitest"
import { useVoiceLab } from "./use-voice-lab"
import { useVoiceLibrary } from "./use-voice-library"
import { voiceLabApi, type VoiceLabPreview } from "@/lib/voice-lab-api"
import { ApiRequestError } from "@/lib/api"
import { DEFAULT_ACOUSTICS } from "@/lib/voice-lab-acoustics"
import { EMPTY_LAB_DRAFT, VOICE_LAB_DRAFT_KEY, readVoiceLabDraft } from "@/lib/voice-lab-draft"
import type { VoiceAsset } from "@/types"
vi.mock("@/lib/voice-lab-api", () => ({ voiceLabApi: { capabilities: vi.fn(), start: vi.fn(), get: vi.fn(), remove: vi.fn(), audio: vi.fn(), save: vi.fn() } }))
const playback = vi.hoisted(() => ({ snapshot: { source: null }, replaceSource: vi.fn(), dispatch: vi.fn() }))
vi.mock("./use-playback-controller", () => ({ usePlaybackOwner: () => playback }))
const voice = { id: "first", name: "First" } as VoiceAsset
const job = { id: "a".repeat(32), status: "success", fingerprint: "b".repeat(64), error: null,
  candidates: [{ id: "c".repeat(32), audioUrl: "/candidate", expiresAt: null }], request: EMPTY_LAB_DRAFT,
  definition: { engine: "qwen-mlx" } } as unknown as VoiceLabPreview
const options = { active: true, voices: [voice], selectedVoiceId: voice.id, providerKey: "private-key", onSaved: vi.fn() }
beforeEach(() => {
  localStorage.clear()
  vi.mocked(voiceLabApi.capabilities).mockResolvedValue({ local: { ready: true, unavailableReason: null }, dspReady: true, remix: { available: true, unavailableReason: null } })
  vi.mocked(voiceLabApi.start).mockResolvedValue(job)
  vi.mocked(voiceLabApi.get).mockResolvedValue(job)
  vi.mocked(voiceLabApi.audio).mockResolvedValue(new Blob(["wav"]))
  vi.mocked(voiceLabApi.remove).mockResolvedValue()
  vi.mocked(voiceLabApi.save).mockResolvedValue({ ...voice, id: "new", name: "New" })
  vi.stubGlobal("URL", { createObjectURL: vi.fn(() => "blob:preview"), revokeObjectURL: vi.fn() })
})
afterEach(() => { cleanup(); vi.clearAllMocks(); vi.unstubAllGlobals() })

it("edits acoustics without rendering again and saves the audition fingerprint", async () => {
  const { result } = renderHook(() => useVoiceLab(options))
  await waitFor(() => expect(result.current.canRender).toBe(true))
  await act(() => result.current.render())
  await waitFor(() => expect(result.current.audition?.url).toBe("blob:preview"))
  act(() => { result.current.setAcoustics({ ...DEFAULT_ACOUSTICS, pitchSemitones: 2 }); result.current.setName("New") })
  await act(() => result.current.save())
  expect(voiceLabApi.start).toHaveBeenCalledOnce()
  expect(voiceLabApi.save).toHaveBeenCalledWith(job.id, expect.objectContaining({ name: "New", expectedFingerprint: job.fingerprint,
    acoustics: expect.objectContaining({ pitchSemitones: 2 }) }), "private-key")
  expect(options.onSaved).toHaveBeenCalledWith(expect.objectContaining({ id: "new" }))
  expect(localStorage.getItem(VOICE_LAB_DRAFT_KEY)).not.toContain("private-key")
  act(() => result.current.changeIdentity({ text: "Changed text" }))
  expect(result.current.audition).toBeNull()
  expect(voiceLabApi.remove).toHaveBeenCalledWith(job.id, "private-key")
})

it("deletes a late preview after cancellation instead of reviving it", async () => {
  let finish!: (value: VoiceLabPreview) => void
  vi.mocked(voiceLabApi.start).mockImplementation(() => new Promise(resolve => { finish = resolve }))
  const { result } = renderHook(() => useVoiceLab(options))
  let pending!: Promise<void>
  act(() => { pending = result.current.render() })
  act(() => result.current.cancel())
  await act(async () => { finish(job); await pending })
  expect(result.current.job).toBeNull()
  expect(voiceLabApi.remove).toHaveBeenCalledWith(job.id, "private-key")
})

it("restores the saved draft and preview after reload", async () => {
  localStorage.setItem(VOICE_LAB_DRAFT_KEY, JSON.stringify({ ...EMPTY_LAB_DRAFT, name: "Draft", sourceVoiceId: voice.id, jobId: job.id, acoustics: { ...DEFAULT_ACOUSTICS, pace: .9 } }))
  const { result, unmount } = renderHook(() => useVoiceLab(options))
  await waitFor(() => expect(result.current.audition).not.toBeNull())
  expect(result.current.draft.name).toBe("Draft")
  expect(result.current.audition?.acoustics?.pace).toBe(.9)
  unmount()
  expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:preview")
})

it("keeps one library entry when saving the same preview again after reload", async () => {
  const savedVoice = { ...voice, id: "new", name: "New" }
  const fetchVoices = vi.fn()
    .mockResolvedValueOnce(new Response(JSON.stringify({ defaultVoiceId: voice.id, voices: [voice] })))
    .mockResolvedValueOnce(new Response(JSON.stringify({ defaultVoiceId: voice.id, voices: [voice, savedVoice] })))
  vi.stubGlobal("fetch", fetchVoices)
  const useWorkspace = () => {
    const library = useVoiceLibrary()
    const lab = useVoiceLab({ ...options, voices: library.voices, selectedVoiceId: library.selectedVoiceId, onSaved: library.addSavedVoice })
    return { library, lab }
  }
  const first = renderHook(useWorkspace)
  await waitFor(() => expect(first.result.current.lab.canRender).toBe(true))
  await act(() => first.result.current.lab.render())
  act(() => first.result.current.lab.setName("New"))
  await act(() => first.result.current.lab.save())
  expect(first.result.current.library.voices.map(item => item.id)).toEqual([voice.id, savedVoice.id])
  first.unmount()

  const restored = renderHook(useWorkspace)
  await waitFor(() => expect(restored.result.current.library.voiceStatus).toBe("success"))
  await waitFor(() => expect(restored.result.current.lab.audition).not.toBeNull())
  await act(() => restored.result.current.lab.save())
  expect(voiceLabApi.save).toHaveBeenCalledTimes(2)
  expect(restored.result.current.library.voices.map(item => item.id)).toEqual([voice.id, savedVoice.id])
  expect(restored.result.current.library.selectedVoiceId).toBe(savedVoice.id)
})

it("rejects malformed drafts and restores safe defaults", () => {
  localStorage.setItem(VOICE_LAB_DRAFT_KEY, JSON.stringify({ ...EMPTY_LAB_DRAFT, acoustics: { ...DEFAULT_ACOUSTICS, pace: 9 } }))
  expect(readVoiceLabDraft()).toEqual(EMPTY_LAB_DRAFT)
})

it("adopts the selected recipe's acoustics when its library entry loads", async () => {
  const acoustics = { ...DEFAULT_ACOUSTICS, pitchSemitones: 2, pace: .9 }
  const recipe = { ...voice, id: "recipe", voiceDefinition: { engine: "qwen-mlx", acoustics } } as VoiceAsset
  const { result, rerender } = renderHook(({ voices }: { voices: VoiceAsset[] }) => useVoiceLab({
    ...options, voices, selectedVoiceId: recipe.id,
  }), { initialProps: { voices: [] as VoiceAsset[] } })
  expect(result.current.canRender).toBe(false)
  rerender({ voices: [voice, recipe] })
  await waitFor(() => expect(result.current.draft.sourceVoiceId).toBe(recipe.id))
  expect(result.current.draft.acoustics).toEqual(acoustics)
  await act(() => result.current.render())
  act(() => result.current.setName("Recipe Copy"))
  await act(() => result.current.save())
  expect(voiceLabApi.save).toHaveBeenCalledWith(job.id, expect.objectContaining({ acoustics }), "private-key")
})

it("preserves explicit draft adjustments when restoring a recipe source", async () => {
  const recipe = { ...voice, voiceDefinition: { engine: "qwen-mlx", acoustics: { ...DEFAULT_ACOUSTICS, pitchSemitones: 2 } } } as VoiceAsset
  const acoustics = { ...DEFAULT_ACOUSTICS, brightnessDb: 3 }
  localStorage.setItem(VOICE_LAB_DRAFT_KEY, JSON.stringify({ ...EMPTY_LAB_DRAFT, sourceVoiceId: recipe.id, acoustics }))
  const { result } = renderHook(() => useVoiceLab({ ...options, voices: [recipe] }))
  await waitFor(() => expect(result.current.canRender).toBe(true))
  expect(result.current.draft.acoustics).toEqual(acoustics)
})

it("invalidates account-bound previews when the provider key changes", async () => {
  localStorage.setItem(VOICE_LAB_DRAFT_KEY, JSON.stringify({ ...EMPTY_LAB_DRAFT, jobId: job.id }))
  const { result, rerender } = renderHook(({ key }) => useVoiceLab({ ...options, providerKey: key }), { initialProps: { key: "first-key" } })
  await waitFor(() => expect(result.current.audition).not.toBeNull())
  rerender({ key: "second-key" })
  await waitFor(() => expect(result.current.draft.jobId).toBeNull())
  expect(result.current.audition).toBeNull()
  expect(voiceLabApi.remove).toHaveBeenCalledWith(job.id, "first-key")
})

it("renders a two-source identity and invalidates it when the balance changes", async () => {
  const { result } = renderHook(() => useVoiceLab({ ...options, voices: [voice, { ...voice, id: "second", name: "Second" }] }))
  act(() => result.current.selectMode("blend"))
  await waitFor(() => expect(result.current.canRender).toBe(true))
  expect(result.current.draft.secondVoiceId).toBe("second")
  await act(() => result.current.render())
  expect(voiceLabApi.start).toHaveBeenCalledWith(expect.objectContaining({ mode: "blend", engine: "qwen-mlx", sourceVoiceId: "first", secondVoiceId: "second", weightB: .5 }), "private-key")
  act(() => result.current.changeIdentity({ weightB: .75 }))
  expect(result.current.audition).toBeNull()
  expect(result.current.draft.jobId).toBeNull()
})

it("requires remix direction and shows the server's expiry rejection", async () => {
  vi.mocked(voiceLabApi.get).mockResolvedValue({ ...job, candidates: [{ ...job.candidates[0], expiresAt: 1 }] })
  vi.mocked(voiceLabApi.save).mockRejectedValueOnce(new Error("This remix preview has expired. Render a fresh preview."))
  const { result } = renderHook(() => useVoiceLab(options))
  act(() => result.current.selectMode("remix"))
  await waitFor(() => expect(result.current.capabilities).not.toBeNull())
  expect(result.current.canRender).toBe(false)
  act(() => result.current.changeIdentity({ prompt: "A warmer speaking voice" }))
  expect(result.current.canRender).toBe(true)
  await act(() => result.current.render())
  await waitFor(() => expect(result.current.expired).toBe(true))
  act(() => result.current.setName("Expired"))
  await act(() => result.current.save())
  expect(voiceLabApi.save).toHaveBeenCalledOnce()
  expect(result.current.error).toBe("This remix preview has expired. Render a fresh preview.")
  expect(options.onSaved).not.toHaveBeenCalled()
})

it("allows recovery of an already-promoted remix after expiry and reload", async () => {
  localStorage.setItem(VOICE_LAB_DRAFT_KEY, JSON.stringify({ ...EMPTY_LAB_DRAFT, mode: "remix", engine: "elevenlabs",
    sourceVoiceId: voice.id, jobId: job.id, name: "Recovered Voice" }))
  vi.mocked(voiceLabApi.get).mockResolvedValue({ ...job, candidates: [{ ...job.candidates[0], expiresAt: 1 }] })
  const { result } = renderHook(() => useVoiceLab(options))
  await waitFor(() => expect(result.current.audition).not.toBeNull())
  expect(result.current.expired).toBe(true)
  await act(() => result.current.save())
  expect(voiceLabApi.save).toHaveBeenCalledWith(job.id, expect.objectContaining({ name: "Recovered Voice", candidateId: job.candidates[0].id }), "private-key")
  expect(options.onSaved).toHaveBeenCalledOnce()
  expect(result.current.saved?.id).toBe("new")
})


it("omits the remembered blend partner when rendering Shape or Remix", async () => {
  const { result } = renderHook(() => useVoiceLab({ ...options, voices: [voice, { ...voice, id: "second" }] }))
  act(() => result.current.selectMode("blend"))
  expect(result.current.draft.secondVoiceId).toBe("second")
  for (const mode of ["shape", "remix"] as const) {
    act(() => result.current.selectMode(mode))
    await act(() => result.current.render())
    expect(voiceLabApi.start).toHaveBeenLastCalledWith(expect.objectContaining({ mode, secondVoiceId: null }), "private-key")
  }
  act(() => result.current.selectMode("blend"))
  await act(() => result.current.render())
  expect(voiceLabApi.start).toHaveBeenLastCalledWith(expect.objectContaining({ mode: "blend", secondVoiceId: "second" }), "private-key")
})


it("preserves separate verification failures when saving a remix", async () => {
  vi.mocked(voiceLabApi.save).mockRejectedValue(new ApiRequestError("Verify the source.", "voice_verification_required"))
  const { result } = renderHook(() => useVoiceLab(options))
  await act(() => result.current.render())
  act(() => result.current.setName("New"))
  await act(() => result.current.save())
  expect(result.current.errorCode).toBe("voice_verification_required")
  expect(result.current.error).toBe("Verify the source.")
})
