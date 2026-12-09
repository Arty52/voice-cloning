import { useEffect, useRef, useState } from "react"
import { ApiRequestError } from "@/lib/api"
import { usePlaybackOwner } from "@/hooks/use-playback-controller"
import { DEFAULT_ACOUSTICS, type AcousticSettings } from "@/lib/voice-lab-acoustics"
import { EMPTY_LAB_DRAFT, readVoiceLabDraft, storeVoiceLabDraft } from "@/lib/voice-lab-draft"
import { voiceLabApi, type VoiceLabCapabilities, type VoiceLabPreview, type PreviewRequest } from "@/lib/voice-lab-api"
import type { PlaybackSource } from "@/lib/voice-ui-contracts"
import type { VoiceAsset } from "@/types"

export function useVoiceLab({ active, voices, selectedVoiceId, providerKey, onSaved }: {
  active: boolean; voices: VoiceAsset[]; selectedVoiceId: string; providerKey: string | null; onSaved: (voice: VoiceAsset) => void
}) {
  const [draft, setDraft] = useState(readVoiceLabDraft)
  const [storedJob, setJob] = useState<VoiceLabPreview | null>(null)
  const job = storedJob?.id === draft.jobId ? storedJob : null
  const [capabilities, setCapabilities] = useState<VoiceLabCapabilities | null>(null)
  const [failure, setError] = useState<string | Error | null>(null)
  const error = failure instanceof Error ? failure.message : failure
  const errorCode = failure instanceof ApiRequestError ? failure.errorCode : job?.errorCode
  const [url, setUrl] = useState<string | null>(null)
  const [starting, setStarting] = useState(false)
  const [saving, setSaving] = useState(false)
  const [saved, setSaved] = useState<VoiceAsset | null>(null)
  const [bypass, setBypass] = useState(false)
  const [now, setNow] = useState(Date.now)
  const sequence = useRef(0)
  const lastKey = useRef(providerKey)
  const playback = usePlaybackOwner("voice-lab")
  const { replaceSource, dispatch } = playback
  const sourceId = draft.sourceVoiceId || selectedVoiceId || voices[0]?.id || ""
  const source = voices.find(voice => voice.id === sourceId)
  const engine = draft.mode === "shape" && source?.voiceDefinition ? source.voiceDefinition.engine : draft.engine
  const candidate = job?.candidates.find(item => item.id === draft.candidateId) ?? job?.candidates[0]
  const candidateAudioUrl = candidate?.audioUrl
  const expired = Boolean(candidate?.expiresAt && candidate.expiresAt * 1000 <= now)
  const rendering = starting || job?.status === "pending" || job?.status === "running"
  const audition: PlaybackSource | null = url && candidate ? {
    id: `voice-lab:${candidate.id}`, kind: "voicePreview", label: "Voice Lab Audition", url,
    acoustics: bypass ? DEFAULT_ACOUSTICS : draft.acoustics,
  } : null

  useEffect(() => {
    if (!active || draft.sourceVoiceId || !source) return
    let disposed = false
    queueMicrotask(() => {
      if (disposed) return
      setDraft(current => current.sourceVoiceId ? current : { ...current, sourceVoiceId: source.id,
        engine: current.mode === "shape" ? source.voiceDefinition?.engine ?? current.engine : current.engine,
        acoustics: current.mode === "shape" ? source.voiceDefinition?.acoustics ?? current.acoustics : current.acoustics })
    })
    return () => { disposed = true }
  }, [active, draft.sourceVoiceId, source])
  useEffect(() => {
    if (!active || !candidate?.expiresAt) return
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [active, candidate?.expiresAt])
  useEffect(() => { storeVoiceLabDraft(draft) }, [draft])
  useEffect(() => {
    const previous = lastKey.current
    lastKey.current = providerKey
    if (previous === providerKey) return
    const revision = ++sequence.current
    if (draft.jobId) void voiceLabApi.remove(draft.jobId, previous).catch(() => {})
    queueMicrotask(() => {
      if (revision !== sequence.current) return
      setJob(null); setUrl(null); setStarting(false); replaceSource(null)
      setDraft(current => ({ ...current, jobId: null, candidateId: "" }))
    })
  }, [providerKey, draft.jobId, replaceSource])
  useEffect(() => {
    if (!active) return
    let disposed = false
    voiceLabApi.capabilities(providerKey).then(value => { if (!disposed) setCapabilities(value) })
      .catch(caught => { if (!disposed) setError(asError(caught)) })
    return () => { disposed = true }
  }, [active, providerKey])
  useEffect(() => { if (!active) replaceSource(null) }, [active, replaceSource])
  useEffect(() => () => { sequence.current++ }, [])
  useEffect(() => {
    if (!draft.jobId) return
    let disposed = false
    let timer: ReturnType<typeof setTimeout>
    const poll = async () => {
      try {
        const next = await voiceLabApi.get(draft.jobId!, providerKey)
        if (disposed) return
        setJob(next)
        if (next.error) setError(next.error)
        if (next.status === "pending" || next.status === "running") timer = setTimeout(poll, 1000)
      } catch (caught) { if (!disposed) { setJob(null); setError(asError(caught)) } }
    }
    void poll()
    return () => { disposed = true; clearTimeout(timer) }
  }, [draft.jobId, providerKey])
  useEffect(() => {
    const abort = new AbortController()
    let objectUrl: string | null = null
    if (candidateAudioUrl) {
      voiceLabApi.audio(candidateAudioUrl, providerKey, abort.signal).then(blob => {
        if (abort.signal.aborted) return
        objectUrl = URL.createObjectURL(blob)
        setUrl(objectUrl)
      }).catch(caught => { if (!abort.signal.aborted) setError(asError(caught)) })
    }
    return () => { abort.abort(); if (objectUrl) URL.revokeObjectURL(objectUrl); replaceSource(null) }
  }, [candidateAudioUrl, providerKey, replaceSource])
  useEffect(() => {
    if (playback.snapshot.source?.id === `voice-lab:${candidate?.id}` && playback.snapshot.source.acoustics !== (bypass ? DEFAULT_ACOUSTICS : draft.acoustics)) {
      dispatch({ type: "setAcoustics", settings: bypass ? DEFAULT_ACOUSTICS : draft.acoustics })
    }
  }, [draft.acoustics, bypass, candidate?.id, dispatch, playback.snapshot.source?.id, playback.snapshot.source?.acoustics])

  function discard() {
    sequence.current++
    if (draft.jobId) void voiceLabApi.remove(draft.jobId, providerKey).catch(() => {})
    setJob(null); setUrl(null); setStarting(false); setSaved(null); replaceSource(null)
    setDraft(current => ({ ...current, jobId: null, candidateId: "" }))
  }
  function changeIdentity(change: Partial<PreviewRequest>) {
    discard(); setError(null)
    setDraft(current => ({ ...current, ...change, sourceVoiceId: change.sourceVoiceId ?? sourceId, jobId: null, candidateId: "" }))
  }
  function selectMode(mode: PreviewRequest["mode"]) {
    const raw = voices.filter(voice => !voice.voiceDefinition)
    const sourceVoiceId = mode === "shape" ? sourceId : raw.find(voice => voice.id === sourceId)?.id ?? raw[0]?.id ?? ""
    const secondVoiceId = raw.find(voice => voice.id === draft.secondVoiceId && voice.id !== sourceVoiceId)?.id
      ?? raw.find(voice => voice.id !== sourceVoiceId)?.id ?? ""
    changeIdentity({ mode, sourceVoiceId, secondVoiceId, engine: mode === "remix" ? "elevenlabs" : mode === "blend" ? "qwen-mlx" : engine })
  }
  function selectSource(id: string) {
    const voice = voices.find(item => item.id === id)
    changeIdentity({ sourceVoiceId: id, engine: voice?.voiceDefinition?.engine ?? engine })
    setDraft(current => ({ ...current, acoustics: voice?.voiceDefinition?.acoustics ?? DEFAULT_ACOUSTICS }))
  }
  async function render() {
    discard(); setError(null); setStarting(true)
    const requestId = sequence.current
    const request: PreviewRequest = { mode: draft.mode, engine, sourceVoiceId: sourceId, secondVoiceId: draft.mode === "blend" ? draft.secondVoiceId || null : null,
      text: draft.text, weightB: draft.weightB, prompt: draft.prompt, strength: draft.strength }
    try {
      const next = await voiceLabApi.start(request, providerKey)
      if (requestId !== sequence.current) { void voiceLabApi.remove(next.id, providerKey).catch(() => {}); return }
      setJob(next)
      setDraft(current => ({ ...current, sourceVoiceId: sourceId, jobId: next.id, candidateId: "" }))
    } catch (caught) { if (requestId === sequence.current) setError(asError(caught)) }
    finally { if (requestId === sequence.current) setStarting(false) }
  }
  async function save() {
    // The backend can recover an already-promoted remix after preview expiry.
    if (!job || !candidate || !draft.name.trim() || saving) return
    setSaving(true); setError(null)
    try {
      const voice = await voiceLabApi.save(job.id, { name: draft.name.trim(), candidateId: candidate.id,
        expectedFingerprint: job.fingerprint, acoustics: draft.acoustics }, providerKey)
      onSaved(voice); setSaved(voice)
    } catch (caught) { setError(asError(caught)) }
    finally { setSaving(false) }
  }
  function selectCandidate(id: string) {
    setUrl(null); replaceSource(null); setSaved(null)
    setDraft(current => ({ ...current, candidateId: id }))
  }
  function setAcoustics(acoustics: AcousticSettings) { setSaved(null); setDraft(current => ({ ...current, acoustics })) }
  function reset() { discard(); setDraft({ ...EMPTY_LAB_DRAFT, sourceVoiceId: sourceId }); setBypass(false); setError(null) }
  const available = engine === "qwen-mlx" ? capabilities?.local.ready : capabilities?.remix.available
  const unavailableReason = engine === "qwen-mlx" ? capabilities?.local.unavailableReason : capabilities?.remix.unavailableReason
  return { draft, source, sourceId, engine, job, candidate, expired, capabilities, error, errorCode, rendering, saving, saved, bypass, audition, playback,
    canRender: Boolean(source && available && capabilities?.dspReady && draft.text.trim() && !rendering && !saving
      && (draft.mode !== "blend" || (draft.secondVoiceId && draft.secondVoiceId !== sourceId && !source.voiceDefinition && voices.some(voice => voice.id === draft.secondVoiceId && !voice.voiceDefinition)))
      && (draft.mode !== "remix" || (draft.prompt.trim().length >= 5 && draft.text.trim().length >= 100 && !source.voiceDefinition))), unavailableReason,
    setBypass, selectSource, selectMode, changeIdentity, selectCandidate, render, save, reset, cancel: discard, setAcoustics,
    setName: (name: string) => { setSaved(null); setDraft(current => ({ ...current, name })) },
    activate: () => { if (audition) replaceSource(audition) },
  }
}
function asError(caught: unknown) { return caught instanceof Error ? caught : new Error("Unable to complete this Voice Lab action.") }
