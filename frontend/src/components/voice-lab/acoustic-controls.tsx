import { TuningInfo } from "@/components/tuning-info"
import { Button } from "@/components/ui/button"
import { Field, FieldDescription, FieldGroup, FieldLabel } from "@/components/ui/field"
import { Slider } from "@/components/ui/slider"
import { DEFAULT_ACOUSTICS, type AcousticSettings } from "@/lib/voice-lab-acoustics"

const controls = [
  {
    key: "pitchSemitones", label: "Pitch", min: -6, max: 6, step: .1, unit: "st",
    description: "Move left for a lower voice, or right for a higher voice.",
    technicalDescription: "Shifts the fundamental frequency (perceived pitch), measured in semitones (st). Formant compensation helps preserve vocal character, while speech duration stays the same.",
  },
  {
    key: "formantSemitones", label: "Formants", min: -3, max: 3, step: .1, unit: "st",
    description: "Move left for a bigger, fuller voice, or right for a smaller, lighter voice.",
    technicalDescription: "Shifts the resonant peaks in the spectral envelope, changing the perceived size of the vocal tract. Negative semitone values lower these resonances; positive values raise them. Fundamental pitch and duration stay the same.",
  },
  {
    key: "brightnessDb", label: "Brightness", min: -6, max: 6, step: .5, unit: "dB",
    description: "Move left for a softer, warmer sound, or right for a brighter, crisper sound.",
    technicalDescription: "Adjusts a high-shelf EQ at 3 kHz, measured in decibels (dB). Negative values reduce upper-frequency energy; positive values boost it. Pitch and timing stay unchanged.",
  },
  {
    key: "pace", label: "Pace", min: .75, max: 1.25, step: .01, unit: "×",
    description: "Move left for slower speech, or right for faster speech.",
    technicalDescription: "Uses time stretching to change duration while preserving pitch. 1.00× keeps the original speed; 0.75× makes audio about 33% longer, and 1.25× makes it 20% shorter.",
  },
] as const
export function AcousticControls({ settings, onChange, disabled }: {
  settings: AcousticSettings; onChange: (settings: AcousticSettings) => void; disabled: boolean
}) {
  return <FieldGroup>
    {controls.map(control => <Field key={control.key} data-disabled={disabled || undefined}>
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-1.5">
          <FieldLabel htmlFor={`lab-${control.key}`}>{control.label}</FieldLabel>
          <TuningInfo id={`lab-${control.key}-technical`} label={control.label} description={control.technicalDescription} />
        </div>
        <output className="text-sm tabular-nums" htmlFor={`lab-${control.key}`}>{settings[control.key].toFixed(control.key === "pace" ? 2 : 1)} {control.unit}</output>
      </div>
      <Slider id={`lab-${control.key}`} aria-label={control.label} aria-describedby={`lab-${control.key}-description`} value={[settings[control.key]]} min={control.min} max={control.max} step={control.step}
        disabled={disabled} onValueChange={([value]) => onChange({ ...settings, [control.key]: value })} />
      <FieldDescription id={`lab-${control.key}-description`}>{control.description}</FieldDescription>
    </Field>)}
    <Button variant="ghost" size="sm" disabled={disabled} onClick={() => onChange(DEFAULT_ACOUSTICS)}>Reset Acoustics</Button>
  </FieldGroup>
}
