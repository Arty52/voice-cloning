import { describe, expect, it } from "vitest"
import { DEFAULT_ACOUSTICS, isAcousticBypass, limiterCurve, limitSample, validAcoustics } from "./voice-lab-acoustics"

describe("Voice Lab Acoustic Contract", () => {
  it("bounds each control and rejects non-finite values", () => {
    expect(validAcoustics(DEFAULT_ACOUSTICS)).toBe(true)
    for (const value of [{ pitchSemitones: 7 }, { formantSemitones: -4 }, { brightnessDb: 7 }, { pace: .5 }, { pace: NaN }]) {
      expect(validAcoustics({ ...DEFAULT_ACOUSTICS, ...value })).toBe(false)
    }
    expect(isAcousticBypass(DEFAULT_ACOUSTICS)).toBe(true)
    expect(isAcousticBypass({ ...DEFAULT_ACOUSTICS, pace: 1.1 })).toBe(false)
  })
  it("preserves low levels and smoothly limits both polarities", () => {
    for (const sample of [-.8, -.1, 0, .1, .8]) expect(limitSample(sample)).toBe(sample)
    expect(limitSample(4)).toBeLessThan(1)
    expect(limitSample(-4)).toBe(-limitSample(4))
    const curve = limiterCurve()
    expect(curve[8192]).toBe(0)
    expect(curve[16384]).toBeCloseTo(limitSample(4), 5)
    expect([...curve].every(Number.isFinite)).toBe(true)
  })
})
