export type AcousticSettings = {
  pitchSemitones: number
  formantSemitones: number
  brightnessDb: number
  pace: number
}

export const DEFAULT_ACOUSTICS: AcousticSettings = { pitchSemitones: 0, formantSemitones: 0, brightnessDb: 0, pace: 1 }
export const DSP_REVISION = "signalsmith-1.3.2-v1"

export function validAcoustics(value: unknown): value is AcousticSettings {
  if (!value || typeof value !== "object") return false
  const v = value as AcousticSettings
  return Object.keys(DEFAULT_ACOUSTICS).every((key) => Number.isFinite(v[key as keyof AcousticSettings])) &&
    Math.abs(v.pitchSemitones) <= 6 && Math.abs(v.formantSemitones) <= 3 &&
    Math.abs(v.brightnessDb) <= 6 && v.pace >= .75 && v.pace <= 1.25
}

export function isAcousticBypass(settings: AcousticSettings) {
  return Object.entries(DEFAULT_ACOUSTICS).every(([key, value]) => settings[key as keyof AcousticSettings] === value)
}

export function limitSample(value: number) {
  const magnitude = Math.abs(value)
  return magnitude <= .8 ? value : Math.sign(value) * (.8 + .18 * Math.tanh((magnitude - .8) / .18))
}

export function limiterCurve() {
  // A preceding 0.25 gain maps the curve's domain to ±4, avoiding early clipping.
  return Float32Array.from({ length: 16385 }, (_, index) => limitSample(8 * index / 16384 - 4))
}
