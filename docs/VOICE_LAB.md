# Voice Lab

Open **Voice Lab** between **Voices** and **Generate Speech**. Start with a voice already in your library, render a short passage, adjust its sound, and save a new voice. The saved voice appears in the existing voice selectors and works in single-voice speech and dialogue.

## Create A Voice

- **Shape**: choose a library voice and an engine. Existing saved voices retain their original engine.
- **Blend**: choose two different source samples and set their identity balance. Local Qwen blends overall voice character; the balance does not independently transfer cadence or other traits.
- **Remix**: choose an eligible ElevenLabs source, describe the desired change, and set remix strength. Render candidates, select one, and save it before its preview expires. This uses the current provider account and may consume credits. Saving promotes the selected candidate into that account.

Identity, source, prompt, balance, and text changes require **Render Preview** again. **Pitch**, **Formants**, **Brightness**, and **Pace** update during playback without another model or provider call. Compare **Original Render** with **Acoustic Edits**. Keyboard arrows operate the sliders. The draft survives page reloads in this browser; provider keys are not part of the draft.

Pitch ranges from −6 to +6 semitones; formants from −3 to +3 semitones; brightness from −6 to +6 dB; pace from 0.75× to 1.25×. Brightness changes the upper-frequency balance, not the full spectral envelope. Pace changes overall speed, not detailed prosody. Breathiness, phonation style, independent cadence transfer, and singing conversion are not separate controls in this version.

## Save And Generate

Enter a **Voice Name**, choose **Save Voice**, then **Use In Generate Speech**. Saving preserves the engine/model revision, source fingerprints, blend weight or provider binding, and acoustic settings. Future speech is generated from this definition; the preview is not used as a new cloning sample. Saved definitions are immutable: select one in Shape and save a new version to make further adjustments.

Local Qwen voices require the local worker, not an ElevenLabs key. Provider remixes require their original provider account. Dialogue can combine both. Provider tuning is hidden for local voices. Generated recordings retain their definition and engine/model provenance; **Voice Recipe** shows the saved acoustic settings. Referenced source voices cannot be deleted while a saved voice depends on them.

## Local Setup

Follow [Local Voice Engine](VOICE_LAB_WORKER.md) and [Acoustic Processing](VOICE_LAB_DSP.md). The frontend stays on 4340 and API on 6420; Qwen/DSP run in the authenticated native worker on 6422. Start the worker before rendering local previews. The workspace reports unavailable capabilities and actionable errors when setup is incomplete.

Qwen identity blending was qualified on this Apple Silicon Mac using Skippy + Court and Court + Art, with the user's listening approval. Results vary by pair and text; audition before saving. See [Evaluation](VOICE_BLEND_EVALUATION.md) and [M2 Max Results](benchmarks/VOICE_BLEND_M2_MAX.md).

All local samples, generated audio, models, tokens, and preview jobs stay in ignored runtime storage. Provider-backed Shape and Remix send the necessary audio/text to ElevenLabs. See [Provider Remix](VOICE_LAB_REMIX.md) for eligibility, candidate lifetime, and account-binding behavior.
