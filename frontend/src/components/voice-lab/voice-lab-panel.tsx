import { AudioLines, Check, Loader2, Save, Sparkles } from "lucide-react"
import { PlaybackControls } from "@/components/audio-player"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import { Card, CardHeader, CardTitle, CardDescription, CardContent, CardFooter } from "@/components/ui/card"
import { Field, FieldDescription, FieldGroup, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { Select, SelectContent, SelectGroup, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Slider } from "@/components/ui/slider"
import { Textarea } from "@/components/ui/textarea"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"
import { cloudVoiceIssueTitle } from "@/lib/cloud-voice-status"
import { useVoiceLab } from "@/hooks/use-voice-lab"
import type { VoiceAsset } from "@/types"
import { AcousticControls } from "./acoustic-controls"
import { AcousticEditSummary } from "./acoustic-edit-summary"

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
  const eligibleVoices = lab.draft.mode === "shape" ? voices : voices.filter(voice => !voice.voiceDefinition)
  return <div className="flex flex-col gap-4">
    <FieldGroup><Field><FieldLabel id="lab-mode-label">Creation Mode</FieldLabel>
      <ToggleGroup type="single" variant="outline" value={lab.draft.mode} aria-labelledby="lab-mode-label" disabled={lab.saving}
        onValueChange={value => { if (value === "shape" || value === "blend" || value === "remix") lab.selectMode(value) }}>
        <ToggleGroupItem className="data-[state=on]:bg-primary/15 data-[state=on]:text-primary" value="shape">Shape</ToggleGroupItem><ToggleGroupItem className="data-[state=on]:bg-primary/15 data-[state=on]:text-primary" value="blend">Blend</ToggleGroupItem><ToggleGroupItem className="data-[state=on]:bg-primary/15 data-[state=on]:text-primary" value="remix">Remix</ToggleGroupItem>
      </ToggleGroup>
      <FieldDescription>{lab.draft.mode === "blend" ? "Combine two source identities locally. The balance changes overall voice character; independent cadence transfer is not available yet."
        : lab.draft.mode === "remix" ? "Describe a change to an eligible ElevenLabs voice, then choose a candidate. Rendering uses provider credits; saving adds the chosen voice to that account."
        : "Start with a voice you already have and shape its acoustic character."}</FieldDescription>
    </Field></FieldGroup>
    {lab.error && <Alert role="alert"><AlertTitle>{cloudVoiceIssueTitle(lab.job?.errorCode) ?? "Voice Lab Needs Attention"}</AlertTitle><AlertDescription>{lab.error}</AlertDescription></Alert>}
    {lab.unavailableReason && <Alert><AlertTitle>Engine Unavailable</AlertTitle><AlertDescription>{lab.unavailableReason}</AlertDescription></Alert>}
    {lab.capabilities && !lab.capabilities.dspReady && <Alert><AlertTitle>Acoustic Processing Unavailable</AlertTitle><AlertDescription>Start the native Voice Lab worker with its acoustic processor to render and save voices.</AlertDescription></Alert>}
    <div className="grid gap-4 xl:grid-cols-2">
      <Card>
        <CardHeader><CardTitle>Voice Identity</CardTitle><CardDescription>Choose a voice and render a short passage before shaping its sound.</CardDescription></CardHeader>
        <CardContent>
          <FieldGroup>
            <Field><FieldLabel htmlFor="lab-source">{lab.draft.mode === "blend" ? "Source A" : "Base Voice"}</FieldLabel>
              <Select value={lab.sourceId} onValueChange={lab.selectSource} disabled={lab.saving}>
                <SelectTrigger id="lab-source"><SelectValue placeholder="Choose a voice" /></SelectTrigger>
                <SelectContent><SelectGroup>{eligibleVoices.map(voice => <SelectItem key={voice.id} value={voice.id}>{voice.name}</SelectItem>)}</SelectGroup></SelectContent>
              </Select>
              {!voices.length && <FieldDescription>Add a source voice in Voices to begin.</FieldDescription>}
            </Field>
            {lab.draft.mode === "blend" && <>
              <Field><FieldLabel htmlFor="lab-source-b">Source B</FieldLabel>
                <Select value={lab.draft.secondVoiceId || ""} onValueChange={secondVoiceId => lab.changeIdentity({ secondVoiceId })} disabled={lab.saving}>
                  <SelectTrigger id="lab-source-b"><SelectValue placeholder="Choose a second voice" /></SelectTrigger>
                  <SelectContent><SelectGroup>{eligibleVoices.filter(voice => voice.id !== lab.sourceId).map(voice => <SelectItem key={voice.id} value={voice.id}>{voice.name}</SelectItem>)}</SelectGroup></SelectContent>
                </Select>
                {eligibleVoices.length < 2 && <FieldDescription>Add two distinct source voices to blend.</FieldDescription>}
              </Field>
              <Field><FieldLabel htmlFor="lab-balance">Identity Balance</FieldLabel>
                <Slider id="lab-balance" aria-label="Identity Balance" min={0} max={100} step={5} value={[Math.round(lab.draft.weightB * 100)]} disabled={lab.saving}
                  onValueChange={([value]) => lab.changeIdentity({ weightB: value / 100 })} />
                <div className="flex justify-between gap-3 text-sm text-muted-foreground"><span>Source A · {Math.round((1 - lab.draft.weightB) * 100)}%</span><span>Source B · {Math.round(lab.draft.weightB * 100)}%</span></div>
              </Field>
            </>}
            {lab.draft.mode === "remix" && <>
              <Field><FieldLabel htmlFor="lab-prompt">Remix Direction</FieldLabel><Textarea id="lab-prompt" value={lab.draft.prompt} maxLength={1000} disabled={lab.saving}
                placeholder="A warmer tone with a relaxed, conversational delivery" onChange={event => lab.changeIdentity({ prompt: event.target.value })} />
                <FieldDescription>Use at least 5 characters. Your source must be owned by this account or allow voice mixing.</FieldDescription>
              </Field>
              <Field><FieldLabel htmlFor="lab-strength">Remix Strength · {Math.round(lab.draft.strength * 100)}%</FieldLabel>
                <Slider id="lab-strength" aria-label="Remix Strength" min={0} max={100} step={5} value={[lab.draft.strength * 100]} disabled={lab.saving}
                  onValueChange={([value]) => lab.changeIdentity({ strength: value / 100 })} />
                <FieldDescription>Higher values allow a greater change from the source identity.</FieldDescription>
              </Field>
            </>}
            <Field><FieldLabel id="lab-engine-label">Voice Engine</FieldLabel>
              <ToggleGroup type="single" variant="outline" value={lab.engine} aria-labelledby="lab-engine-label" disabled={lab.saving || lab.draft.mode !== "shape" || Boolean(lab.source?.voiceDefinition)}
                onValueChange={value => { if (value === "qwen-mlx" || value === "elevenlabs") lab.changeIdentity({ engine: value }) }}>
                <ToggleGroupItem className="data-[state=on]:bg-primary/15 data-[state=on]:text-primary" value="qwen-mlx">Local Qwen</ToggleGroupItem><ToggleGroupItem className="data-[state=on]:bg-primary/15 data-[state=on]:text-primary" value="elevenlabs">ElevenLabs</ToggleGroupItem>
              </ToggleGroup>
              <FieldDescription>{lab.engine === "qwen-mlx" ? "Runs on this Mac. Saved voices keep their local engine." : "Uses your active ElevenLabs account and provider credits."}</FieldDescription>
            </Field>
            <Field><FieldLabel htmlFor="lab-text">Preview Text</FieldLabel><Textarea id="lab-text" value={lab.draft.text} maxLength={1000} rows={4} disabled={lab.saving}
              onChange={event => lab.changeIdentity({ text: event.target.value })} /><FieldDescription>Identity and text changes require a new render. Acoustic edits update during playback.{lab.draft.mode === "remix" ? " Remix previews require at least 100 characters." : ""}</FieldDescription></Field>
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
        {lab.job && lab.job.candidates.length > 1 && <FieldGroup><Field><FieldLabel id="lab-candidate-label">Remix Candidate</FieldLabel>
          <ToggleGroup type="single" variant="outline" value={lab.candidate?.id} aria-labelledby="lab-candidate-label" disabled={lab.saving}
            onValueChange={value => { if (value) lab.selectCandidate(value) }}>
            {lab.job.candidates.map((candidate, index) => <ToggleGroupItem className="data-[state=on]:bg-primary/15 data-[state=on]:text-primary" key={candidate.id} value={candidate.id}>Candidate {index + 1}</ToggleGroupItem>)}
          </ToggleGroup>
        </Field></FieldGroup>}
        {lab.expired && <Alert><AlertTitle>Preview Expired</AlertTitle><AlertDescription>If a previous save reached your provider account, Save Voice can finish it. Otherwise, render a fresh preview.</AlertDescription></Alert>}
        {lab.audition ? <>
          <div className="mb-3 flex flex-col gap-3">
            <ToggleGroup type="single" variant="outline" value={lab.bypass ? "original" : "shaped"} aria-label="Audition Version"
              onValueChange={value => { if (value) lab.setBypass(value === "original") }}>
              <ToggleGroupItem className="data-[state=on]:bg-primary/15 data-[state=on]:text-primary" value="original">
                <Check aria-hidden="true" className={lab.bypass ? "size-3.5" : "invisible size-3.5"} />Original Render
              </ToggleGroupItem>
              <ToggleGroupItem className="data-[state=on]:bg-primary/15 data-[state=on]:text-primary" value="shaped">
                <Check aria-hidden="true" className={lab.bypass ? "invisible size-3.5" : "size-3.5"} />Acoustic Edits
              </ToggleGroupItem>
            </ToggleGroup>
            <AcousticEditSummary settings={lab.audition.acoustics!} bypass={lab.bypass} />
          </div>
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
