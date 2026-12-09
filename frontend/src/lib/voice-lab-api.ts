import { ApiRequestError, providerHeaders } from "@/lib/api"
import type { AcousticSettings } from "@/lib/voice-lab-acoustics"
import type { VoiceDefinition } from "@/lib/voice-definition"
import type { VoiceAsset } from "@/types"

export type PreviewRequest = {
  mode: "shape" | "blend" | "remix"
  sourceVoiceId: string
  secondVoiceId?: string | null
  engine: VoiceDefinition["engine"]
  text: string
  weightB: number
  prompt: string
  strength: number
}
export type VoiceLabCapabilities = {
  local: { ready: boolean; unavailableReason: string | null }
  dspReady: boolean
  remix: { available: boolean; unavailableReason: string | null }
}
export type VoiceLabPreview = {
  id: string
  status: "pending" | "running" | "success" | "error" | "canceled" | "interrupted"
  fingerprint: string
  request: PreviewRequest
  definition: VoiceDefinition
  error: string | null
  errorCode?: string | null
  candidates: { id: string; audioUrl: string; contentType: string; expiresAt: number | null }[]
}
async function request(path: string, key: string | null, init?: RequestInit) {
  const response = await fetch(path, { ...init, headers: { ...providerHeaders({ providerKey: key }), "Content-Type": "application/json" } })
  if (!response.ok) {
    const payload = await response.json().catch(() => null)
    throw new ApiRequestError(typeof payload?.detail === "string" ? payload.detail : "Unable to complete the Voice Lab request.", typeof payload?.errorCode === "string" ? payload.errorCode : null)
  }
  return response
}
const base = "/api/voice-lab"
export const voiceLabApi = {
  capabilities: async (key: string | null): Promise<VoiceLabCapabilities> => (await request(`${base}/capabilities`, key)).json(),
  start: async (input: PreviewRequest, key: string | null): Promise<VoiceLabPreview> => (await request(`${base}/previews`, key, { method: "POST", body: JSON.stringify(input) })).json(),
  get: async (id: string, key: string | null): Promise<VoiceLabPreview> => (await request(`${base}/previews/${id}`, key)).json(),
  remove: async (id: string, key: string | null) => { await request(`${base}/previews/${id}`, key, { method: "DELETE" }) },
  audio: async (url: string, key: string | null, signal: AbortSignal) => (await request(url, key, { signal })).blob(),
  save: async (id: string, input: { name: string; candidateId: string; expectedFingerprint: string; acoustics: AcousticSettings }, key: string | null): Promise<VoiceAsset> =>
    (await (await request(`${base}/previews/${id}/save`, key, { method: "POST", body: JSON.stringify(input) })).json()).voice,
}
