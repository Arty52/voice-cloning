import { copySubtitleTiming } from "@/lib/subtitle-timing"
import type {
  GeneratedAudioAdjustedSetting,
  GeneratedAudioMultiVoiceSegmentMetadata,
  GeneratedAudioMultiVoiceMetadata,
  GeneratedAudioMultiVoiceTuningSummary,
  GeneratedAudioTuningMetadata,
  ProviderTuningControl,
  ProviderTuningValue,
  SpeechJob,
  UserTuningPreset,
  VoiceProvider,
  VoiceTuningValues,
} from "@/types"
import { resolveNominalTuningValue, tuningControlValuesEqual, voiceTuningValuesEqual } from "@/lib/voice-tuning"

export type GeneratedAudioMultiVoiceTuningSegment = Pick<
  GeneratedAudioMultiVoiceSegmentMetadata,
  "voiceId" | "voiceName" | "voiceSettings"
>

type BuildGeneratedAudioTuningMetadataInput = {
  provider: VoiceProvider | null | undefined
  selectedPresetId: string
  tuning: VoiceTuningValues
  userPreset?: UserTuningPreset | null
}

const NUMBER_FORMATTER = new Intl.NumberFormat(undefined, {
  maximumFractionDigits: 2,
})

export function buildGeneratedAudioTuningMetadata({
  provider,
  selectedPresetId,
  tuning,
  userPreset,
}: BuildGeneratedAudioTuningMetadataInput): GeneratedAudioTuningMetadata | null {
  if (!provider) {
    return null
  }

  const preset =
    selectedPresetId === "custom"
      ? null
      : provider.tuning.presets.find((candidate) => candidate.id === selectedPresetId) ?? null
  const adjustedSettings = provider.tuning.controls
    .map((control) => adjustedSettingForControl(control, provider.tuning.defaultValues, tuning))
    .filter((setting): setting is GeneratedAudioAdjustedSetting => setting !== null)

  return {
    adjustedSettings,
    mode: userPreset ? "userPreset" : preset ? "preset" : adjustedSettings.length > 0 ? "custom" : "default",
    presetId: userPreset?.id ?? preset?.id ?? null,
    presetLabel: userPreset?.name ?? preset?.label ?? null,
    providerId: provider.id,
    providerLabel: provider.label,
    userPreset: userPreset
      ? {
          id: userPreset.id,
          name: userPreset.name,
          providerId: userPreset.providerId,
          settings: { ...userPreset.settings },
          voicePresetId: userPreset.voicePresetId,
        }
      : null,
  }
}

/** A recording only names a shared preset when every recorded segment uses it. */
export function buildGeneratedAudioJobTuningMetadata(
  job: SpeechJob,
  input: BuildGeneratedAudioTuningMetadataInput,
): GeneratedAudioTuningMetadata | null {
  const metadata = buildGeneratedAudioTuningMetadata(input)
  if (!metadata || !input.provider) return metadata
  const defaults = input.provider.tuning.defaultValues
  // Missing recorded settings do not prove a shared preset: copied legacy rows
  // may inherit a different baseline tuning than the current revision context.
  const uniform = job.segments.every(segment => segment.voiceSettings != null && voiceTuningValuesEqual(
    { ...defaults, ...segment.voiceSettings }, { ...defaults, ...input.tuning },
  ))
  return uniform ? metadata : { ...metadata, mode: "custom", presetId: null, presetLabel: null, userPreset: null, adjustedSettings: [] }
}

export function buildGeneratedAudioMultiVoiceMetadata(
  job: SpeechJob,
  provider?: VoiceProvider | null,
  synthesizedSegmentIds?: string[]
): GeneratedAudioMultiVoiceMetadata {
  const voiceCounts = new Map<string, { segmentCount: number; voiceId: string; voiceName: string }>()
  for (const segment of job.segments) {
    const current = voiceCounts.get(segment.voiceId)
    if (current) {
      current.segmentCount += 1
    } else {
      voiceCounts.set(segment.voiceId, {
        segmentCount: 1,
        voiceId: segment.voiceId,
        voiceName: segment.voiceName,
      })
    }
  }
  const tuningSummaries = provider ? buildGeneratedAudioMultiVoiceTuningSummaries(job.segments, provider) : []

  return {
    synthesizedCharacterCount: job.segments.filter(segment => synthesizedSegmentIds === undefined || synthesizedSegmentIds.includes(segment.id))
      .reduce((total, segment) => total + (segment.characterCount ?? segment.text.length), 0),
    jobId: job.id,
    resultSha256: job.resultSha256,
    segmentCount: job.segments.length,
    segments: job.segments.map((segment) => ({
      assignmentKind: segment.assignmentKind,
      characterCount: segment.characterCount,
      generationCount: segment.generationCount,
      id: segment.id,
      index: segment.index,
      resultSha256: segment.resultSha256,
      text: segment.text,
      voiceId: segment.voiceId,
      voiceName: segment.voiceName,
      voiceSettings: segment.voiceSettings,
      ...(segment.voiceDefinition ? { voiceDefinition: segment.voiceDefinition } : {}),
      ...(segment.providerId ? { providerId: segment.providerId } : {}),
      ...(segment.modelId ? { modelId: segment.modelId } : {}),
      ...copySubtitleTiming(segment),
    })),
    ...(tuningSummaries.length > 0 ? { tuningSummaries } : {}),
    voices: Array.from(voiceCounts.values()),
  }
}

export function buildGeneratedAudioMultiVoiceTuningSummaries(
  segments: GeneratedAudioMultiVoiceTuningSegment[],
  provider: VoiceProvider
): GeneratedAudioMultiVoiceTuningSummary[] {
  const summaries: GeneratedAudioMultiVoiceTuningSummary[] = []
  const seenSummaryIds = new Set<string>()

  for (const segment of segments) {
    const adjustedSettings = provider.tuning.controls
      .map((control) => adjustedSettingForControl(control, provider.tuning.defaultValues, segment.voiceSettings ?? {}))
      .filter((setting): setting is GeneratedAudioAdjustedSetting => setting !== null)
    if (adjustedSettings.length === 0) {
      continue
    }

    const id = `${segment.voiceId}:${settingSignature(adjustedSettings)}`
    if (seenSummaryIds.has(id)) {
      continue
    }
    seenSummaryIds.add(id)
    summaries.push({
      adjustedSettings,
      id,
      voiceId: segment.voiceId,
      voiceName: segment.voiceName,
    })
  }

  return summaries
}

function settingSignature(settings: GeneratedAudioAdjustedSetting[]) {
  return settings.map((setting) => `${setting.id}=${String(setting.value)}`).join(";")
}

function adjustedSettingForControl(
  control: ProviderTuningControl,
  defaultValues: VoiceTuningValues,
  tuning: VoiceTuningValues
): GeneratedAudioAdjustedSetting | null {
  const nominalValue = resolveNominalTuningValue(control, defaultValues)
  const submittedValue = tuning[control.id] ?? nominalValue

  if (tuningControlValuesEqual(control, submittedValue, nominalValue)) {
    return null
  }

  return {
    id: control.id,
    label: control.label,
    nominalValue,
    nominalValueLabel: formatTuningValue(control, nominalValue),
    value: submittedValue,
    valueLabel: formatTuningValue(control, submittedValue),
  }
}

function formatTuningValue(control: ProviderTuningControl, value: ProviderTuningValue) {
  if (control.type === "select") {
    return control.options?.find((option) => String(option.value) === String(value))?.label ?? String(value)
  }

  if (control.type === "toggle") {
    return value === true || value === "true" ? "On" : "Off"
  }

  if (typeof value === "number") {
    return NUMBER_FORMATTER.format(value)
  }

  return String(value)
}
