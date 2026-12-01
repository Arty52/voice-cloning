import { Badge } from "@/components/ui/badge"
import { DEFAULT_ACOUSTICS, type AcousticSettings } from "@/lib/voice-lab-acoustics"

const settingsDisplay = [
  { key: "pitchSemitones", label: "Pitch", unit: "st", precision: 1 },
  { key: "formantSemitones", label: "Formants", unit: "st", precision: 1 },
  { key: "brightnessDb", label: "Brightness", unit: "dB", precision: 1 },
  { key: "pace", label: "Pace", unit: "×", precision: 2 },
] as const

/** Describes the audition's effective settings, including the original-render bypass. */
export function AcousticEditSummary({ settings, bypass }: { settings: AcousticSettings; bypass: boolean }) {
  const edits = settingsDisplay.filter(({ key }) => settings[key] !== DEFAULT_ACOUSTICS[key])

  return <div aria-label="Audition Acoustic Settings" className="flex min-h-7 flex-wrap gap-2" role="group">
    {bypass ? <Badge>Acoustic Edits Bypassed</Badge> : edits.length === 0 ? <Badge>No Acoustic Edits</Badge> : edits.map(({ key, label, unit, precision }) => (
      <Badge key={key} variant="modified" title={`${label} default: ${DEFAULT_ACOUSTICS[key].toFixed(precision)} ${unit}`}>
        {label} {key !== "pace" && settings[key] > 0 ? "+" : ""}{settings[key].toFixed(precision)} {unit}
      </Badge>
    ))}
  </div>
}
