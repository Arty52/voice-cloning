import { AudioLines, Loader2, Save, Sparkles } from "lucide-react"
import { PlaybackControls } from "@/components/audio-player"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import { Card, CardHeader, CardTitle, CardDescription, CardContent, CardFooter } from "@/components/ui/card"
import { Field, FieldDescription, FieldGroup, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { Select, SelectContent, SelectGroup, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Textarea } from "@/components/ui/textarea"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"
import { useVoiceLab } from "@/hooks/use-voice-lab"
import type { VoiceAsset } from "@/types"
import { AcousticControls } from "./acoustic-controls"

export function VoiceLabPanel({ active, voices, selectedVoiceId, providerKey, onSaved, onGenerate }: {
  active: boolean; voices: VoiceAsset[]; selectedVoiceId: string; providerKey: string | null
  onSaved: (voice: VoiceAsset) => void; onGenerate: () => void
}) {
  const lab = useVoiceLab({ active, voices, selectedVoiceId, providerKey, onSaved })
  return <VoiceLabWorkspace lab={lab} voices={voices} onGenerate={onGenerate} />
}

/** Presentation only: the hook owns rendering, saved drafts, URLs, and playback. */
export function VoiceLabWorkspace({ lab, voices, onGenerate }: {
  lab: ReturnType<typeof useVoiceLab>; voices: VoiceAsset[]; onGenerate: () => void
}) {
  return <div className="flex flex-col gap-4">
    {lab.error && <Alert role="alert"><AlertTitle>Voice Lab Needs Attention</AlertTitle><AlertDescription>{lab.error}</AlertDescription></Alert>}
    {lab.unavailableReason && <Alert><AlertTitle>Engine Unavailable</AlertTitle><AlertDescription>{lab.unavailableReason}</AlertDescription></Alert>}
    {lab.capabilities && !lab.capabilities.dspReady && <Alert><AlertTitle>Acoustic Processing Unavailable</AlertTitle><AlertDescription>Start the native Voice Lab worker with its acoustic processor to render and save voices.</AlertDescription></Alert>}
    <div className="grid gap-4 xl:grid-cols-2">
      <Card>
        <CardHeader><CardTitle>Voice Identity</CardTitle><CardDescription>Choose a voice and render a short passage before shaping its sound.</CardDescription></CardHeader>
        <CardContent>
          <FieldGroup>
            <Field><FieldLabel htmlFor="lab-source">Base Voice</FieldLabel>
              <Select value={lab.sourceId} onValueChange={lab.selectSource} disabled={lab.saving}>
                <SelectTrigger id="lab-source"><SelectValue placeholder="Choose a voice" /></SelectTrigger>
                <SelectContent><SelectGroup>{voices.map(voice => <SelectItem key={voice.id} value={voice.id}>{voice.name}</SelectItem>)}</SelectGroup></SelectContent>
              </Select>
              {!voices.length && <FieldDescription>Add a source voice in Voices to begin.</FieldDescription>}
            </Field>
            <Field><FieldLabel id="lab-engine-label">Voice Engine</FieldLabel>
              <ToggleGroup type="single" variant="outline" value={lab.engine} aria-labelledby="lab-engine-label" disabled={lab.saving || Boolean(lab.source?.voiceDefinition)}
                onValueChange={value => { if (value === "qwen-mlx" || value === "elevenlabs") lab.changeIdentity({ engine: value }) }}>
                <ToggleGroupItem value="qwen-mlx">Local Qwen</ToggleGroupItem><ToggleGroupItem value="elevenlabs">ElevenLabs</ToggleGroupItem>
              </ToggleGroup>
              <FieldDescription>{lab.engine === "qwen-mlx" ? "Runs on this Mac. Saved voices keep their local engine." : "Uses your active ElevenLabs account and provider credits."}</FieldDescription>
            </Field>
            <Field><FieldLabel htmlFor="lab-text">Preview Text</FieldLabel><Textarea id="lab-text" value={lab.draft.text} maxLength={1000} rows={4} disabled={lab.saving}
              onChange={event => lab.changeIdentity({ text: event.target.value })} /><FieldDescription>Identity and text changes require a new render. Acoustic edits update during playback.</FieldDescription></Field>
          </FieldGroup>
        </CardContent>
        <CardFooter>
          <Button disabled={!lab.canRender} onClick={() => void lab.render()}>{lab.rendering ? <Loader2 data-icon="inline-start" className="animate-spin" /> : <Sparkles data-icon="inline-start" />}Render Preview</Button>
          {lab.rendering && <Button variant="secondary" onClick={lab.cancel}>Cancel Render</Button>}
          <Button variant="ghost" disabled={lab.saving} onClick={lab.reset}>Reset Draft</Button>
        </CardFooter>
      </Card>
      <Card>
        <CardHeader><CardTitle>Acoustic Shape</CardTitle><CardDescription>Adjust while listening. These settings are baked into the saved voice’s future speech.</CardDescription></CardHeader>
        <CardContent><AcousticControls settings={lab.draft.acoustics} disabled={lab.saving} onChange={lab.setAcoustics} /></CardContent>
      </Card>
    </div>
    <Card>
      <CardHeader><CardTitle>Audition & Save</CardTitle><CardDescription>Compare the rendered identity with your acoustic edits, then save a reusable voice.</CardDescription></CardHeader>
      <CardContent>
        {lab.audition ? <>
          <ToggleGroup type="single" variant="outline" value={lab.bypass ? "original" : "shaped"} aria-label="Audition Version"
            onValueChange={value => { if (value) lab.setBypass(value === "original") }}>
            <ToggleGroupItem value="original">Original Render</ToggleGroupItem><ToggleGroupItem value="shaped">Acoustic Edits</ToggleGroupItem>
          </ToggleGroup>
          <PlaybackControls ariaLabel="Voice Lab Audition" source={lab.audition} controller={lab.playback} onActivate={lab.activate} />
        </> : <Alert><AudioLines aria-hidden="true" /><AlertDescription>{lab.rendering ? "Rendering your voice preview…" : lab.job?.status === "success" ? "Loading preview audio…" : "Render a preview to audition this voice."}</AlertDescription></Alert>}
        <FieldGroup><Field><FieldLabel htmlFor="lab-name">Voice Name</FieldLabel><Input id="lab-name" maxLength={255} placeholder="Give your voice a name" value={lab.draft.name} disabled={lab.saving} onChange={event => lab.setName(event.target.value)} /></Field></FieldGroup>
        {lab.saved && <Alert><AlertTitle>Voice Saved</AlertTitle><AlertDescription>{lab.saved.name} is ready in your voice library.</AlertDescription></Alert>}
      </CardContent>
      <CardFooter>
        <Button disabled={!lab.audition || lab.job?.status !== "success" || !lab.draft.name.trim() || lab.saving || Boolean(lab.saved)} onClick={() => void lab.save()}>
          {lab.saving ? <Loader2 data-icon="inline-start" className="animate-spin" /> : <Save data-icon="inline-start" />}{lab.saving ? "Saving Voice" : "Save Voice"}</Button>
        {lab.saved && <Button variant="secondary" onClick={onGenerate}>Use In Generate Speech</Button>}
      </CardFooter>
    </Card>
  </div>
}
