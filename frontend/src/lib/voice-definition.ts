import type { AcousticSettings } from "@/lib/voice-lab-acoustics"

export type VoiceDefinition = {
  schemaVersion: 1
  kind: "shape" | "blend" | "remix"
  engine: "qwen-mlx" | "elevenlabs"
  modelId: string
  modelRevision: string
  sources: { voiceId: string; sha256: string }[]
  weightB: number
  acoustics: AcousticSettings
  dspRevision: string
  providerBinding: { voiceId: string; accountFingerprint: string } | null
  remixPrompt: string | null
}

export function isLocalVoice(voice: { voiceDefinition?: VoiceDefinition | null } | null | undefined) {
  return voice?.voiceDefinition?.engine === "qwen-mlx"
}
