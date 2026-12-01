import { act, cleanup, renderHook, waitFor, fireEvent } from "@testing-library/react"
import { afterEach, beforeEach, expect, it, vi } from "vitest"
import { PlaybackControllerProvider, usePlaybackController } from "./use-playback-controller"
import { DEFAULT_ACOUSTICS } from "@/lib/voice-lab-acoustics"
import { createShapedPlaybackSession } from "@/lib/shaped-playback-session"

vi.mock("@/lib/shaped-playback-session", () => ({ createShapedPlaybackSession: vi.fn() }))
const shaped = { duration: 10, play: vi.fn(async () => {}), pause: vi.fn(), seek: vi.fn(), setRate: vi.fn(), setSettings: vi.fn() }
const dispose = vi.fn()
const source = { id: "lab", kind: "voicePreview" as const, label: "Audition", url: "blob:lab", acoustics: DEFAULT_ACOUSTICS }
const raw = { id: "raw", kind: "voicePreview" as const, label: "Original", url: "blob:raw" }
function wrapper({ children }: { children: React.ReactNode }) { return <PlaybackControllerProvider>{children}</PlaybackControllerProvider> }
beforeEach(() => {
  shaped.seek.mockReset()
  vi.spyOn(HTMLMediaElement.prototype, "load").mockImplementation(() => {})
  vi.spyOn(HTMLMediaElement.prototype, "pause").mockImplementation(() => {})
  vi.spyOn(HTMLMediaElement.prototype, "play").mockResolvedValue()
  vi.mocked(createShapedPlaybackSession).mockReturnValue({ ready: Promise.resolve(shaped), dispose } as unknown as ReturnType<typeof createShapedPlaybackSession>)
})
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.clearAllMocks() })

it("auditions edits and seeking without reloading audio", async () => {
  const { result, unmount } = renderHook(usePlaybackController, { wrapper })
  act(() => { result.current.dispatch({ type: "replaceSource", source }); result.current.dispatch({ type: "play" }) })
  await waitFor(() => expect(result.current.snapshot.status).toBe("playing"))
  const settings = { ...DEFAULT_ACOUSTICS, formantSemitones: 1, pace: .9 }
  act(() => { result.current.dispatch({ type: "seek", positionSeconds: 4 }); result.current.dispatch({ type: "setAcoustics", settings }) })
  expect(shaped.seek).toHaveBeenLastCalledWith(4)
  expect(shaped.setSettings).toHaveBeenLastCalledWith(settings)
  expect(createShapedPlaybackSession).toHaveBeenCalledTimes(1)
  fireEvent.error(document.querySelector("audio")!)
  expect(result.current.snapshot.status).toBe("playing")
  act(() => result.current.dispatch({ type: "pause" }))
  expect(shaped.pause).toHaveBeenCalled()
  unmount()
  expect(dispose).toHaveBeenCalledOnce()
})

it("cannot start a replaced preview when decoding finishes", async () => {
  let finish!: (value: typeof shaped) => void
  vi.mocked(createShapedPlaybackSession).mockReturnValue({ ready: new Promise(resolve => { finish = resolve }), dispose } as unknown as ReturnType<typeof createShapedPlaybackSession>)
  const { result } = renderHook(usePlaybackController, { wrapper })
  act(() => { result.current.dispatch({ type: "replaceSource", source }); result.current.dispatch({ type: "play" }); result.current.dispatch({ type: "replaceSource", source: raw }) })
  await act(async () => finish(shaped))
  expect(shaped.play).not.toHaveBeenCalled()
  expect(dispose).toHaveBeenCalledOnce()
  expect(result.current.snapshot.source?.id).toBe("raw")
})

it("honors pause during loading and reuses decoded audio on resume", async () => {
  let finish!: (value: typeof shaped) => void
  vi.mocked(createShapedPlaybackSession).mockReturnValue({ ready: new Promise(resolve => { finish = resolve }), dispose } as unknown as ReturnType<typeof createShapedPlaybackSession>)
  const { result } = renderHook(usePlaybackController, { wrapper })
  act(() => { result.current.dispatch({ type: "replaceSource", source }); result.current.dispatch({ type: "play" }); result.current.dispatch({ type: "pause" }) })
  await act(async () => finish(shaped))
  expect(shaped.play).not.toHaveBeenCalled()
  expect(result.current.snapshot.loadState).toBe("ready")
  act(() => result.current.dispatch({ type: "play" }))
  await waitFor(() => expect(shaped.play).toHaveBeenCalledOnce())
  expect(createShapedPlaybackSession).toHaveBeenCalledOnce()
})

it("stops at the selected range", async () => {
  const { result } = renderHook(usePlaybackController, { wrapper })
  act(() => { result.current.dispatch({ type: "replaceSource", source }); result.current.dispatch({ type: "playRange", startSeconds: 1, endSeconds: 3 }) })
  await waitFor(() => expect(shaped.play).toHaveBeenCalledOnce())
  act(() => vi.mocked(createShapedPlaybackSession).mock.calls[0][1](3.2, false))
  expect(shaped.seek).toHaveBeenLastCalledWith(3)
  expect(result.current.snapshot).toMatchObject({ currentTimeSeconds: 3, status: "paused", activeRange: null })
})

it.each(["seek", "skip"] as const)("preserves the range endpoint when %s crosses it", async intent => {
  shaped.seek.mockImplementation(position => vi.mocked(createShapedPlaybackSession).mock.calls[0][1](position, false))
  const { result } = renderHook(usePlaybackController, { wrapper })
  act(() => { result.current.dispatch({ type: "replaceSource", source }); result.current.dispatch({ type: "playRange", startSeconds: 1, endSeconds: 3 }) })
  await waitFor(() => expect(result.current.snapshot.status).toBe("playing"))
  act(() => result.current.dispatch(intent === "seek" ? { type: "seek", positionSeconds: 5 } : { type: "skip", seconds: 4 }))
  expect(shaped.seek).toHaveBeenLastCalledWith(3)
  expect(result.current.snapshot).toMatchObject({ currentTimeSeconds: 3, status: "paused", activeRange: null })
  act(() => result.current.dispatch({ type: "play" }))
  await waitFor(() => expect(result.current.snapshot.status).toBe("playing"))
  expect(shaped.seek).toHaveBeenLastCalledWith(3)
})

it("surfaces worklet errors and ignores errors from a replaced source", async () => {
  const { result } = renderHook(usePlaybackController, { wrapper })
  act(() => { result.current.dispatch({ type: "replaceSource", source }); result.current.dispatch({ type: "play" }) })
  await waitFor(() => expect(result.current.snapshot.status).toBe("playing"))
  const fail = vi.mocked(createShapedPlaybackSession).mock.calls[0][2]
  act(() => fail(new Error("Worklet unavailable")))
  expect(result.current.snapshot).toMatchObject({ status: "paused", error: "Unable to play this preview." })
  act(() => result.current.dispatch({ type: "replaceSource", source: raw }))
  act(() => fail(new Error("Late failure")))
  expect(result.current.snapshot.error).toBeNull()
})

it("marks failed shaped initialization as an error and allows a fresh retry", async () => {
  vi.mocked(createShapedPlaybackSession).mockImplementationOnce(() => ({
    ready: Promise.reject(new Error("Unable to decode")), dispose,
  } as ReturnType<typeof createShapedPlaybackSession>))
  const { result } = renderHook(usePlaybackController, { wrapper })
  act(() => { result.current.dispatch({ type: "replaceSource", source }); result.current.dispatch({ type: "play" }) })
  await waitFor(() => expect(result.current.snapshot.status).toBe("error"))
  expect(result.current.snapshot.loadState).toBe("error")
  expect(dispose).toHaveBeenCalledOnce()
  act(() => result.current.dispatch({ type: "play" }))
  await waitFor(() => expect(result.current.snapshot.status).toBe("playing"))
  expect(result.current.snapshot).toMatchObject({ loadState: "ready", error: null })
  expect(createShapedPlaybackSession).toHaveBeenCalledTimes(2)
})
