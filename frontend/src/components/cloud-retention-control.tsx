import { Field, FieldDescription, FieldLabel } from "@/components/ui/field"
import { Badge } from "@/components/ui/badge"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"
import { CLOUD_RETENTION_LABELS } from "@/lib/cloud-voice-status"
import type { CloudRetention } from "@/types"

export function CloudRetentionControl({ value, disabled, permanentlyProtected, onChange }: {
  value: CloudRetention
  disabled: boolean
  permanentlyProtected: boolean
  onChange: (value: CloudRetention) => void
}) {
  return <Field>
    <FieldLabel>Cloud Retention</FieldLabel>
    {permanentlyProtected ? <Badge variant="secondary">Protected Remix</Badge> :
      <ToggleGroup className="max-w-full flex-wrap" spacing={4} aria-label="Cloud Retention" type="single" value={value} disabled={disabled} variant="outline" size="sm"
        onValueChange={next => { if (next === "normal" || next === "prefer" || next === "never") onChange(next) }}>
        {Object.entries(CLOUD_RETENTION_LABELS).map(([key, label]) => <ToggleGroupItem className="data-[state=on]:bg-primary/15 data-[state=on]:text-primary" key={key} value={key}>{label}</ToggleGroupItem>)}
      </ToggleGroup>}
    <FieldDescription>{permanentlyProtected
      ? "This saved remix cannot be recreated from its preview, so Studio never rotates it."
      : "Prefer To Keep rotates only after Normal voices. Never Rotate can block a new voice when slots are full. Frequently used voices are kept longer within each tier. Protection does not reserve a slot; profiles sharing a clone use the strongest protection."}</FieldDescription>
  </Field>
}
