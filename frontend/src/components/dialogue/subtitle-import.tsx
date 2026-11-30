import { Field, FieldDescription, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"

type Props = { disabled: boolean; isReading: boolean; onFileSelect: (file: File) => void }

export function SubtitleImport({ disabled, isReading, onFileSelect }: Props) {
  return (
    <Field className="mb-4" data-disabled={disabled || isReading}>
      <FieldLabel htmlFor="subtitle-file">Import Subtitles</FieldLabel>
      <Input id="subtitle-file" type="file" accept=".srt,.vtt" disabled={disabled || isReading}
        aria-describedby="subtitle-import-description" onChange={event => {
          const file = event.target.files?.[0]
          event.target.value = ""
          if (file) onFileSelect(file)
        }} />
      <FieldDescription id="subtitle-import-description">
        {isReading ? "Reading subtitle cues…" : "SRT or VTT, up to 128 KB. Use one Source Voice for an unlabeled file, or label every cue with a character to map voices."}
      </FieldDescription>
    </Field>
  )
}
