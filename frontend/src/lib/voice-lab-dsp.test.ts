import { afterEach, expect, it, vi } from "vitest"
import { ShapedPlayback } from "./voice-lab-dsp"
import createStretch from "signalsmith-stretch"
import { DEFAULT_ACOUSTICS } from "./voice-lab-acoustics"

const stretch = vi.hoisted(() => ({ configure: vi.fn(), addBuffers: vi.fn(), schedule: vi.fn(), stop: vi.fn(),
  connect: vi.fn((node) => node), disconnect: vi.fn(), port: { close: vi.fn() } }))
vi.mock("signalsmith-stretch", () => ({ default: vi.fn(async () => stretch) }))

function fixture() {
  const node = () => ({ connect: vi.fn((next) => next), disconnect: vi.fn(), stop: vi.fn(), start: vi.fn(),
    gain: { value: 1, setTargetAtTime: vi.fn() }, frequency: { value: 3000 } })
  const buffer = { duration: 3, length: 72000, numberOfChannels: 1, sampleRate: 24000, getChannelData: () => new Float32Array(72000), copyToChannel: vi.fn() }
  const context = { currentTime: 0, sampleRate: 24000, destination: node(), createBuffer: () => buffer, createBufferSource: node,
    createGain: node, createBiquadFilter: node, createWaveShaper: node, resume: vi.fn(async () => {}) }
  return { context, buffer, create: (callback = vi.fn()) => ShapedPlayback.create(context as unknown as AudioContext, buffer as unknown as AudioBuffer, callback) }
}

afterEach(() => { vi.useRealTimers(); vi.clearAllMocks() })

it("keeps input position continuous across pace changes and seeking", async () => {
  vi.useFakeTimers()
  const f = fixture()
  const playback = await f.create()
  await playback.play()
  f.context.currentTime = .5
  expect(playback.currentTime).toBe(.5)
  playback.setSettings({ ...DEFAULT_ACOUSTICS, pace: 1.25, pitchSemitones: 3 })
  f.context.currentTime = 1.5
  expect(playback.currentTime).toBe(1.75)
  playback.seek(.25)
  expect(stretch.schedule).toHaveBeenLastCalledWith(expect.objectContaining({ input: .25, rate: 1.25, semitones: 3, formantCompensation: true }))
  playback.pause()
  f.context.currentTime = 2
  expect(playback.currentTime).toBe(.25)
  playback.dispose()
  expect(stretch.port.close).toHaveBeenCalled()
})

it("does not resume after pause while browser permission is pending", async () => {
  const f = fixture()
  let finish!: () => void
  f.context.resume.mockImplementation(() => new Promise<void>((resolve) => { finish = resolve }))
  const playback = await f.create()
  const pending = playback.play()
  playback.pause()
  finish()
  await pending
  expect(playback.isPlaying).toBe(false)
  playback.dispose()
})

it("reports end once and releases the monitoring timer", async () => {
  vi.useFakeTimers()
  const f = fixture(), onTime = vi.fn()
  const playback = await f.create(onTime)
  await playback.play()
  f.context.currentTime = 4
  vi.advanceTimersByTime(80)
  expect(onTime).toHaveBeenCalledExactlyOnceWith(3, true)
  expect(playback.isPlaying).toBe(false)
  playback.dispose()
  expect(vi.getTimerCount()).toBe(0)
})


it("handles a worklet stop rejection during pause and disposal", async () => {
  const f = fixture()
  const playback = await f.create()
  stretch.stop.mockRejectedValue(new Error("Worklet closed"))
  playback.pause()
  playback.dispose()
  await Promise.resolve()
  expect(playback.isPlaying).toBe(false)
  stretch.stop.mockReset()
})


it("reports failed scheduling without reporting successful completion", async () => {
  const f = fixture(), onTime = vi.fn(), onError = vi.fn()
  const playback = await ShapedPlayback.create(f.context as unknown as AudioContext, f.buffer as unknown as AudioBuffer, onTime, undefined, onError)
  stretch.schedule.mockRejectedValueOnce(new Error("Worklet unavailable"))
  playback.setSettings({ ...DEFAULT_ACOUSTICS, pitchSemitones: 1 })
  await playback.play()
  await Promise.resolve()
  expect(onError).toHaveBeenCalledWith(expect.any(Error))
  expect(onTime).not.toHaveBeenCalledWith(expect.any(Number), true)
  expect(playback.isPlaying).toBe(false)
  playback.dispose()
})


it("keeps the input slot required by buffered playback while the worklet is inactive", async () => {
  const f = fixture()
  const playback = await f.create()
  expect(createStretch).toHaveBeenCalledWith(f.context, { numberOfInputs: 1, numberOfOutputs: 1, outputChannelCount: [1] })
  playback.dispose()
})
