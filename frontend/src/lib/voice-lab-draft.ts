import { DEFAULT_ACOUSTICS, validAcoustics, type AcousticSettings } from "@/lib/voice-lab-acoustics"
import type { PreviewRequest } from "@/lib/voice-lab-api"

export const VOICE_LAB_DRAFT_KEY = "voice-lab-draft-v1"
export type VoiceLabDraft = PreviewRequest & { version: 1; name: string; acoustics: AcousticSettings; jobId: string | null; candidateId: string }
export const EMPTY_LAB_DRAFT: VoiceLabDraft = {
  version: 1, mode: "shape", sourceVoiceId: "", secondVoiceId: "", engine: "qwen-mlx", weightB: .5,
  text: "A familiar voice can take on a new character. Listen to the warmth, the rhythm, and the space between the words. Every small change tells a different story.",
  prompt: "", strength: .5, name: "", acoustics: DEFAULT_ACOUSTICS, jobId: null, candidateId: "",
}
export function readVoiceLabDraft(): VoiceLabDraft {
  try {
    const value = JSON.parse(localStorage.getItem(VOICE_LAB_DRAFT_KEY) || "null")
    if (!value || value.version !== 1 || !validAcoustics(value.acoustics)) return EMPTY_LAB_DRAFT
    if (!["shape", "blend", "remix"].includes(value.mode) || !["qwen-mlx", "elevenlabs"].includes(value.engine)) return EMPTY_LAB_DRAFT
    for (const key of ["name", "sourceVoiceId", "secondVoiceId", "text", "prompt", "candidateId"]) {
      if (typeof value[key] !== "string" || value[key].length > 1000) return EMPTY_LAB_DRAFT
    }
    if (![value.weightB, value.strength].every(v => Number.isFinite(v) && v >= 0 && v <= 1)) return EMPTY_LAB_DRAFT
    return { ...EMPTY_LAB_DRAFT, mode: value.mode, engine: value.engine, name: value.name, sourceVoiceId: value.sourceVoiceId,
      secondVoiceId: value.secondVoiceId, text: value.text, prompt: value.prompt, weightB: value.weightB, strength: value.strength,
      acoustics: value.acoustics, candidateId: value.candidateId,
      jobId: typeof value.jobId === "string" && /^[a-f0-9]{32}$/.test(value.jobId) ? value.jobId : null }
  } catch { return EMPTY_LAB_DRAFT }
}
export function storeVoiceLabDraft(value: VoiceLabDraft) {
  try { localStorage.setItem(VOICE_LAB_DRAFT_KEY, JSON.stringify(value)) } catch { /* Private browsing can disable storage. */ }
}
