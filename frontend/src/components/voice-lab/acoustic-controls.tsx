import { Button } from "@/components/ui/button"
import { Field, FieldDescription, FieldGroup, FieldLabel } from "@/components/ui/field"
import { Slider } from "@/components/ui/slider"
import { DEFAULT_ACOUSTICS, type AcousticSettings } from "@/lib/voice-lab-acoustics"

const controls = [
  { key: "pitchSemitones", label: "Pitch", min: -6, max: 6, step: .1, unit: "st", description: "Lower or raise the speaking pitch." },
  { key: "formantSemitones", label: "Formants", min: -3, max: 3, step: .1, unit: "st", description: "Shift vocal resonance while keeping pitch independent." },
  { key: "brightnessDb", label: "Brightness", min: -6, max: 6, step: .5, unit: "dB", description: "Soften or brighten the upper frequencies." },
  { key: "pace", label: "Pace", min: .75, max: 1.25, step: .01, unit: "×", description: "Change delivery speed without changing pitch." },
] as const
export function AcousticControls({ settings, onChange, disabled }: {
  settings: AcousticSettings; onChange: (settings: AcousticSettings) => void; disabled: boolean
}) {
  return <FieldGroup>
    {controls.map(control => <Field key={control.key} data-disabled={disabled || undefined}>
      <div className="flex items-center justify-between gap-2">
        <FieldLabel htmlFor={`lab-${control.key}`}>{control.label}</FieldLabel>
        <output className="text-sm tabular-nums" htmlFor={`lab-${control.key}`}>{settings[control.key].toFixed(control.key === "pace" ? 2 : 1)} {control.unit}</output>
      </div>
      <Slider id={`lab-${control.key}`} aria-label={control.label} value={[settings[control.key]]} min={control.min} max={control.max} step={control.step}
        disabled={disabled} onValueChange={([value]) => onChange({ ...settings, [control.key]: value })} />
      <FieldDescription>{control.description}</FieldDescription>
    </Field>)}
    <Button variant="ghost" size="sm" disabled={disabled} onClick={() => onChange(DEFAULT_ACOUSTICS)}>Reset Acoustics</Button>
  </FieldGroup>
}
