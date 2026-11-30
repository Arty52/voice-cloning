export type CueTiming = { startTimeMs?: number | null; endTimeMs?: number | null }

export function hasSubtitleTiming(cue: CueTiming) {
  return cue.startTimeMs != null || cue.endTimeMs != null
}

export function copySubtitleTiming(cue: CueTiming): CueTiming {
  return hasSubtitleTiming(cue) ? { startTimeMs: cue.startTimeMs, endTimeMs: cue.endTimeMs } : {}
}

export function subtitleTimingError(cues: CueTiming[]): string | null {
  if (!cues.some(hasSubtitleTiming)) return null
  if (cues.length > 500) return "Timed speech supports at most 500 cues."
  let previousEnd = 0
  for (const [index, cue] of cues.entries()) {
    const { startTimeMs: start, endTimeMs: end } = cue
    if (typeof start !== "number" || typeof end !== "number" || !Number.isSafeInteger(start) || !Number.isSafeInteger(end) || start < 0 || end <= start || end > 3_600_000) {
      return `Cue ${index + 1} needs valid start and end times within a one-hour timeline.`
    }
    if (start < previousEnd) return `Cue ${index + 1} overlaps or precedes the previous cue. Use ordered, non-overlapping cues.`
    previousEnd = end
  }
  return null
}

export function formatSubtitleTime(milliseconds: number) {
  const hours = Math.floor(milliseconds / 3_600_000)
  const minutes = Math.floor(milliseconds / 60_000) % 60
  const seconds = Math.floor(milliseconds / 1000) % 60
  return `${String(hours).padStart(2, "0")}:${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")}.${String(milliseconds % 1000).padStart(3, "0")}`
}
