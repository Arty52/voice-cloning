import { afterEach, expect, it, vi } from "vitest"
import { ApiRequestError, resumeSpeechJob, updateVoice } from "./api"

afterEach(() => vi.unstubAllGlobals())
it("preserves structured verification errors", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ detail: "Verify the voice.", errorCode: "voice_verification_required" }), { status: 409 })))
  await expect(resumeSpeechJob("job", "key")).rejects.toMatchObject({ errorCode: "voice_verification_required", message: "Verify the voice." })
  await expect(resumeSpeechJob("job", "key")).rejects.toBeInstanceOf(ApiRequestError)
})
it("saves retention through the local API without a provider key", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ voices: [] }))))
  await updateVoice("character", { cloudRetention: "never" })
  expect(fetch).toHaveBeenCalledWith("/api/voices/character", { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ cloudRetention: "never" }) })
})
