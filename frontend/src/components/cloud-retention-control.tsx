import { Field, FieldDescription, FieldLabel } from "@/components/ui/field"
import { Badge } from "@/components/ui/badge"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"
import type { CloudRetention } from "@/types"

export const CLOUD_RETENTION_LABELS: Record<CloudRetention, string> = {
  normal: "Normal", prefer: "Prefer To Keep", never: "Never Rotate",
}

export function CloudRetentionControl({ value, disabled, permanentlyProtected, onChange }: {
  value: CloudRetention
  disabled: boolean
  permanentlyProtected: boolean
  onChange: (value: CloudRetention) => void
}) {
  return <Field>
    <FieldLabel>Cloud Retention</FieldLabel>
    {permanentlyProtected ? <Badge variant="secondary">Protected Remix</Badge> :
      <ToggleGroup aria-label="Cloud Retention" type="single" value={value} disabled={disabled} variant="outline" size="sm"
        onValueChange={next => { if (next === "normal" || next === "prefer" || next === "never") onChange(next) }}>
        {Object.entries(CLOUD_RETENTION_LABELS).map(([key, label]) => <ToggleGroupItem key={key} value={key}>{label}</ToggleGroupItem>)}
      </ToggleGroup>}
    <FieldDescription>{permanentlyProtected
      ? "This saved remix cannot be recreated from its preview, so Studio never rotates it."
      : "Prefer To Keep rotates only after Normal voices. Never Rotate can block a new voice when slots are full. Frequently used voices are kept longer within each tier. Protection does not reserve a slot; profiles sharing a clone use the strongest protection."}</FieldDescription>
  </Field>
}
