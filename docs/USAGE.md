# Usage Guide

This guide covers local setup, provider key handling, and the sidebar workflow for Voice Clone Lab.

## Prerequisites

- Docker and Docker Compose
- An ElevenLabs API key for the built-in provider
- Optional for host development:
  - Python 3.14+
  - Node.js 24.15+ (Node 24.x)
  - FFmpeg for multi-voice speech job assembly
- Optional for local sample processing:
  - Demucs, when `SAMPLE_PROCESSING_ENGINE=demucs`
  - Cargo, a C compiler, pkg-config, and Opus development headers when the host platform has no prebuilt `sphn` wheel; on Debian or Ubuntu install `cargo gcc pkg-config libopus-dev`

## ElevenLabs API Key Permissions

For a restricted ElevenLabs API key, grant the least-privilege permissions below. The Developer Console may show human-readable labels instead of raw scope names; choose the matching product permission.

| Permission scope | Access type | Required for |
| --- | --- | --- |
| `text_to_speech` | Generate/execute | Generate speech through `POST /v1/text-to-speech/{voice_id}`. This can consume credits. |
| `create_instant_voice_clone` | Write/create | Clone a new uploaded sample through `POST /v1/voices/add`. This is needed the first time a sample hash is not already in the local clone cache. |
| `models_read` | Read | Load `GET /v1/models` for the model selector and model-rate estimate metadata. |
| `user_read` | Read | Load `GET /v1/user/subscription` for quota and remaining-credit display. |

`models_read` and `user_read` are not required to generate speech, but the Cost & Quota panel will show model or quota metadata as unavailable without them. Keep key restrictions enabled and add only the scopes this app needs.

## From Zero To One

Clone the repository:

```sh
git clone https://github.com/Arty52/voice-cloning.git
cd voice-cloning
```

Create your local environment file:

```sh
cp .env.example .env
```

Optionally edit `.env` and add your ElevenLabs key as the backend fallback:

```sh
ELEVENLABS_API_KEY=your_key_here  # optional when you use Provider & Usage
ELEVENLABS_MODEL_ID=eleven_multilingual_v2
```

Docker includes FFmpeg for multi-voice speech job assembly. Optionally enable local sample processing for Trim Silence only:

```sh
INSTALL_SAMPLE_PROCESSING=1
SAMPLE_PROCESSING_ENGINE=ffmpeg
SAMPLE_PROCESSING_FFMPEG_COMMAND=ffmpeg
SAMPLE_PROCESSING_TIMEOUT_SECONDS=900
SPEECH_JOB_SEGMENT_GAP_MS=250
```

`SPEECH_JOB_SEGMENT_GAP_MS` is the default combined-result handoff gap for multi-voice speech jobs. The Generate Speech UI can opt a single job out of that default by sending `segmentGapMs: 0`.

To also enable Isolate Voice through Demucs, use the Demucs engine and add the Demucs-specific settings:

```sh
SAMPLE_PROCESSING_ENGINE=demucs
SAMPLE_PROCESSING_FFMPEG_COMMAND=ffmpeg
SAMPLE_PROCESSING_DEMUCS_COMMAND=demucs
SAMPLE_PROCESSING_DEMUCS_MODEL=htdemucs
SAMPLE_PROCESSING_DEMUCS_DEVICE=  # optional, such as cpu, cuda, or mps when supported
SAMPLE_PROCESSING_TIMEOUT_SECONDS=900
SPEECH_JOB_SEGMENT_GAP_MS=250
```

To enable Speaker Separation, accept the Hugging Face model conditions for `pyannote/speaker-diarization-community-1`, create a Hugging Face access token, and set:

```sh
INSTALL_DIARIZATION=1
SAMPLE_PROCESSING_ENABLE_DIARIZATION=1
SAMPLE_PROCESSING_PYANNOTE_MODEL=pyannote/speaker-diarization-community-1
SAMPLE_PROCESSING_HF_TOKEN=hf_...
SAMPLE_PROCESSING_WHISPER_MODEL=medium
SAMPLE_PROCESSING_WHISPER_DEVICE=cpu
SAMPLE_PROCESSING_WHISPER_COMPUTE_TYPE=int8
PYANNOTE_METRICS_ENABLED=0
```

Leave `SAMPLE_PROCESSING_ENGINE` blank to keep Isolate Voice and Trim Silence unavailable. Leave `SAMPLE_PROCESSING_ENABLE_DIARIZATION=0` to keep Speaker Separation unavailable. Leave `INSTALL_SAMPLE_PROCESSING=0` and `INSTALL_DIARIZATION=0` to skip the heavier optional model dependencies. When you change either install flag, rebuild the stack with `make recycle`; the backend image always includes FFmpeg and installs CPU-only PyTorch/Torchaudio/TorchCodec wheels plus the requested optional backend extras only when needed.

Multi-voice speech job audio under `storage/speech-jobs/`, Demucs, pyannote, and faster-whisper model downloads, separated stems, normalized job output, and local caches are runtime data and should not be committed. Docker stores model caches under ignored `storage/model-cache/`.

Start the app:

```sh
make up
```

Open the UI:

```text
http://localhost:4340
```

The UI opens on `Overview`. The sidebar separates the core `Workflow` from standalone `Features`:

1. `Prepare Audio` (`#prepare`, optional step 0): choose Add Voice for ready samples or Process Source Media for cleanup, trimming, and speaker extraction before saving.
2. `Voices` (`#voices`, step 1): select, preview, rename, and manage local voice samples, then save default voice tuning for future generations.
3. `Generate Speech` (`#generate`, step 2): enter text, optionally assign selected text spans to saved voices, review the latest result, play combined and segment results, and regenerate multi-voice segments with contextual voice or tuning overrides. Selecting a saved voice uses that voice's saved tuning for the active provider when present, otherwise its mapped voice preset or provider defaults.
4. `Generated Audio` (`#archive`, optional): play, download, remove, clear, server-export, or browser-mirror saved generated MP3s. With backend persistence configured, the archive streams from the server; otherwise it falls back to browser IndexedDB. Multi-Voice archive metadata is preserved in both modes.
5. `Provider & Usage` (`#provider`): add an ElevenLabs key if `.env` does not provide one, confirm `.env` fallback, check Cost & Quota, and choose a model if model metadata is available.

`Features` currently contains `Transcript` (`#transcript`), a standalone capability for transcribing complete local audio, editing the result, exporting text, and saving selected speakers as voices. It is not a voice-synthesis workflow step.

The API is available at:

```text
http://localhost:6420
```

## Voice Preset Assignments

Each local voice has a provider-independent voice preset assignment. Choose Standard Narration for balanced reading, or Animated Dialogue for more expressive delivery, when saving a new voice or editing the selected voice in the Voice Library.

The assignment is saved as local voice metadata and is not a provider clone id or provider secret. In `#voices`, Voice Tuning is collapsed by default inside the selected voice. It starts from saved tuning for the active provider when that voice has it. Otherwise it starts from the active provider preset mapped to the voice assignment. If the active provider has no saved tuning and no matching mapped preset, Voice Tuning uses that provider's default values instead. Edits are local draft changes until you choose Save Voice Tuning, and Reset Changes restores the draft to the currently saved voice metadata without sending a PATCH. Saving tuning in `#voices` opens a confirmation because it updates the voice default for future generations; segment-level tuning in `#generate` remains a one-off override unless you explicitly save generated segment tuning back to that voice.

User Tuning Presets are named tuning profiles you create from the active Voice Tuning draft. When `DATABASE_URL` is configured, they are stored by the backend and survive browser resets. Without backend persistence, they use browser-local storage as a transition fallback. Applying a user preset selects its settings for generation, and manual tuning edits clear that selection until you save or update a preset again. Generated Audio metadata keeps a snapshot of the preset id, name, provider, voice preset, and settings used for that generation.

Existing voices or older manifests without an assignment default to Standard Narration. Existing voices without saved provider tuning behave as before and resolve tuning from their preset assignment.

## Multi-Voice Generation

In `#generate`, select script text in the native textarea and choose `Assign Voice` to attach that span to a saved voice. Desktop uses a Popover voice picker; mobile uses a Sheet. Unassigned text uses the currently selected Source voice when generation starts, so single-voice generation remains the default path when no assignments exist. Generate Speech uses saved voice tuning defaults from `#voices`; only row and segment tuning controls act as contextual overrides on this page.

Assignments are tied to the exact script text that existed when the span was selected. Editing the textarea after assigning voices marks the assignment set stale and blocks multi-voice generation until you clear/reassign voices or restore the exact text. The frontend sends ordered text segments to the backend rather than character offsets, and the backend verifies that the segment text joins back to the submitted script exactly.

Successful multi-voice jobs show the combined result in Latest Generated Audio with a Multi-Voice badge, segment count, and voice summary. The segment section lets you play each generated segment, optionally choose a different saved voice for that segment, and regenerate it. Regeneration rebuilds the combined result and stores a new archive entry. The Generated Audio archive preserves Multi-Voice metadata for saved combined results; segment playback is available for the latest active backend job.

## Privacy Model

Provider keys can come from either `.env` on the FastAPI backend or the `Provider & Usage` section in the browser UI. A browser-saved key is stored in `localStorage`; browser code sends it only to the local API through `X-Voice-Provider-Key`, and the backend uses that active key to authenticate provider requests for the selected `providerId`. A browser key takes precedence over `.env`; clearing it falls back to `.env` when the built-in ElevenLabs `ELEVENLABS_API_KEY` is configured.

The backend never returns key material from `.env` or browser headers. Browser `localStorage` is local developer-tool storage, not encrypted secret storage; clear the key in `Provider & Usage` or browser site data to remove a saved GUI key. When backend persistence is configured, non-secret app preferences such as selected model, Natural Handoffs, and generated-audio storage limit can be stored in Postgres; provider API keys are excluded from that settings API.

Voice samples and their local manifest metadata are stored under `assets/voices/` and are ignored by git. When a long upload is saved with its original source retained, the backend stores the original under `assets/voices/sources/` and still sends only the active excerpt sample to the provider. Process Source Media staged sources and preview clips are runtime-only under ignored `storage/sample-processing/sources/` and are deleted when replaced or after the job is accepted. Cloned voice cache data is written under `storage/`, scoped by provider and key fingerprint, and ignored by git. Multi-voice speech job segment and combined audio files are runtime-only under ignored `storage/speech-jobs/`. Generated MP3 output is saved to the server archive when `DATABASE_URL` is configured, with files under `GENERATED_AUDIO_STORAGE_DIR`; browser IndexedDB remains the local fallback and migration source. Server export mirrors canonical archive files only to backend-owned `GENERATED_AUDIO_EXPORT_DIR`. Browser folder export is separate: the UI stores a File System Access directory handle in IndexedDB, rechecks write permission before mirroring, and never sends the selected local path to the backend.

Text, voice samples, selected model id, and provider-specific tuning settings are sent to the active provider when you generate speech. Subscription and model metadata are fetched through the backend when the configured key has the required read permissions. Review the active provider's policies and obtain consent before cloning or generating with any voice.

## Cost Notes

Providers may charge credits for text-to-speech and voice cloning. For the built-in ElevenLabs provider, the main usage levers are:

- text length
- selected ElevenLabs model
- whether a voice sample has already been cloned and cached

The Cost & Quota panel in `Provider & Usage` shows a pre-run estimate and the remaining provider-reported character quota when available. Estimates are approximate. After a generation, the app shows the actual `X-Character-Count` response header when the provider supplies it. Generated Audio entries also show browser-measured generation time; this is the local request duration from starting generation until the browser receives the audio blob, not provider-reported compute time.

The optional live smoke test calls ElevenLabs and may consume credits.

Canceling single-voice generation aborts the browser request and lets the local API stop waiting on the in-flight operation. Multi-voice speech jobs can also be canceled through the local job API while pending or running. ElevenLabs does not currently expose a server-side cancel endpoint for text-to-speech requests, so a canceled generation may still consume credits for provider work already in flight.

## Local Development

Install host dependencies:

```sh
make setup
```

Run all checks:

```sh
make check
```

Useful Docker commands:

```sh
make logs
make down
make recycle
make destroy
```

Run an optional live smoke test after the Docker stack is running:

```sh
make smoke-live
```

This calls ElevenLabs with the real API key, may consume credits, and writes `storage/smoke-output.mp3`.

## Browser Voice Recording

The Add Voice panel in `#prepare` can record through the browser microphone or fall back to file upload. Browser recordings are encoded as local WAV files before they are sent to the backend, avoiding browser-specific `MediaRecorder` container differences across Safari, Chrome, Edge on Windows, and Firefox. Recordings stop before the backend's 10 MB active-sample upload cap; most devices can record up to 90 seconds, while very high sample-rate devices may stop sooner.

Recording requires a browser that supports microphone access on `localhost` and user permission for the microphone. If permission is denied or the microphone API is unavailable, use Sample File upload instead.

## Long Uploaded Samples

The Add Voice panel in `#prepare` can prepare a provider-sized window from a longer local upload. The browser decodes the selected file, defaults short files to their full duration, and defaults long files to the first provider-sized window. For the built-in ElevenLabs provider, the window maximum is 120 seconds and the recommended range is 60-120 seconds.

The cropper has two save modes:

- `Save Excerpt`: send only the selected excerpt as the active `sampleFile`.
- `Keep Original`: send the selected excerpt as the active `sampleFile` and retain the original upload locally as `sourceFile` for traceability or future recropping.

Cropped excerpts are encoded in the browser as mono 16 kHz WAV files so a two-minute active sample stays below the default 10 MB active upload cap. The backend normalizes newly saved active samples to mono 16 kHz WAV before storing them under `assets/voices/` and sends only that active sample to the provider for cloning. When the UI sends `sampleMode=sourceWindow`, the original `sourceFile` is retained locally under `assets/voices/sources/`; it remains ignored by git, is capped by `MAX_SOURCE_UPLOAD_BYTES` which defaults to 1 GB, and is not sent to the provider.

If the browser cannot decode the selected file type, choose a shorter browser-decodable file such as WAV, MP3, M4A, or WebM. This rollout intentionally avoids server-side audio transcoding so local source files and generated excerpts remain easy to reason about in a public repository.

## Sample Processing

### Transcript Workspace

Open `#transcript` from the standalone `Features` group to process a complete MP3, WAV, M4A, M4B, AAC, OGG, or FLAC file with the local Speaker Separation pipeline. Unlike the range-oriented Process Source Media flow, Transcript sends the selected file directly to the job and does not apply the 120-second source-range default. Language and speaker count are detected automatically. The latest job id is retained in browser local storage, so a running job resumes after reload and the latest terminal result is restored while the backend still has that job.

After processing, use Voice Name to replace placeholder labels, select one or more dialogue turns to reassign them, and edit Dialogue Text for persistent corrections. Export is disabled until corrected text is saved. Markdown and TXT exports include every turn in chronological order and can optionally prefix each turn with `[HH:MM:SS]`. Add Selected Voices saves any chosen speakers through the same atomic, provider-safe speaker save path used by Prepare Audio; long streams are reduced to the best speech-dense excerpt only when required by provider limits.

`Prepare Audio` is a separate optional workflow from `Voices`. Start with Add Voice when the sample is ready to save, or Process Source Media when the source needs cleanup before it becomes a library voice. Current processing operations are Prepare Voice, Isolate Voice, Trim Silence, and optional Speaker Separation.

Set `SAMPLE_PROCESSING_ENGINE=ffmpeg` to enable Trim Silence and ranked Prepare Voice. Set `SAMPLE_PROCESSING_ENGINE=demucs` to enable Isolate Voice, Trim Silence, and Prepare Voice with optional cleaning. Set `SAMPLE_PROCESSING_ENABLE_DIARIZATION=1` to add Speaker Separation and per-speaker Prepare Voice candidates alongside either engine, or by itself when `SAMPLE_PROCESSING_ENGINE` is blank. When Demucs is enabled, Isolate Voice runs the configured Demucs command with the `htdemucs` model by default, extracts the vocals stem, then runs FFmpeg to normalize the result to mono 16 kHz WAV. Trim Silence runs FFmpeg `silenceremove`, trims leading, trailing, and long interior empty sections, then normalizes the result to mono 16 kHz WAV. Speaker Separation normalizes the source with FFmpeg, runs pyannote Community-1 locally for speaker turns, runs faster-whisper locally with word timestamps, maps transcript text to speakers by time overlap, then generates one mono 16 kHz WAV per speaker. Existing saved voices show Process From choices. Original Recording is recommended when `sourceFilePath` exists and uses the retained full upload/source file. If no retained original exists, Original Recording is unavailable and Saved Sample is used instead. Choose Saved Sample to process the current library sample. Uploaded files can also be processed without first saving them as voices.

Prepare Voice streams large sources to disk, optionally runs Isolate Voice, optionally runs Speaker Separation, detects nonsilent speech on the cleaned/intermediate source, ranks voice-dense windows up to 120 seconds, runs final Trim Silence-style cleanup, and outputs mono 16 kHz WAV candidates. Candidate saves go through the same Voice Library path as processed samples and include prepare metadata.

You can run one operation or stack multiple operations in one backend-owned workflow. The recommended stack is Clean Up Voice, Split Speakers, then Tighten Pauses. When all three are selected, voice isolation runs first, Speaker Separation runs on the isolated audio, and Trim Silence tightens each generated speaker stream. When Split Speakers is not selected, Trim Silence tightens the single current audio result.

In `#prepare`, Process Source Media defaults to Easy Prepare. Choose a saved voice, upload an audio file, or upload a video file, then keep Easy Prepare selected for ranked candidates or select one or more advanced Workflow Stack cards before starting. Audio File uploads support MP3, WAV, M4A, M4B, AAC, OGG, and FLAC. Video File uploads support local `.mp4`, `.m4v`, and `.mov` sources with `video/mp4`, `video/x-m4v`, or `video/quicktime`; WebM, MKV, AVI, WMV, FLV, TS, MTS, and M2TS are deferred. Add Voice still expects browser-decodable ready samples for its crop preview path, so use Process Source Media for audiobook-style M4B sources or local video clips that need speech extraction.

When you upload source media, the backend stages and inspects it before job creation. Audio sources with chapter metadata show a Source Selection list: choose one or more chapters, optionally play bounded preview clips, and start processing only after at least one chapter is selected. Sources without chapters show a manual range slider with start/end time, selected duration, and preview playback. Video sources show the browser's native video controls when the staged media is playable in the current browser, plus the same Source Selection range controls. The backend records available audio stream metadata and extracts from the first audio stream by default; track selection UI is deferred. The selected chapter or range is extracted to mono 16 kHz WAV for processing; unselected parts of a large file are not fed into the job. Staged sources are cleaned up when you replace the upload or after the job is accepted.

Easy Prepare shows Clean Voice, Trim Non-Spoken Audio, and Detect Speakers toggles; Clean Voice is available only with Demucs, Detect Speakers is available only with diarization, and Trim Non-Spoken Audio is enabled by default. Selected cards show selected-state styling, each selected operation with presets exposes its own preset control, and the running job shows Workflow Progress with Queued, Running, Complete, Error, or Canceled steps. Large local files can take several minutes; selecting only the needed chapters or range keeps processing bounded. The intended local runtime budget for a 1 GB selected source is about 15 minutes on a capable machine.

Isolation Strength offers four presets. Fast uses fewer Demucs shifts for quick previews. Balanced is the default and preserves the original behavior. Clean keeps Balanced separation and adds conservative FFmpeg high-pass/low-pass cleanup. Max Isolation uses the finetuned `htdemucs_ft` model with higher shifts and overlap; it is slower and requires that model to be available locally.

Trim Aggressiveness offers three presets. Light trims only quieter or longer empty regions. Balanced is the default and preserves a small amount of room tone. Aggressive trims shorter or louder empty regions for tighter samples.

Speaker Separation is diarized speaker-turn extraction, not true neural unmixing of simultaneous speakers. If two people overlap, V1 assigns transcript text and retained time ranges to the best matching detected speaker rather than separating both voices from the same audio moment.

Processed results are candidates, not automatic voice-library entries. Sample Processing never refines, overwrites, or replaces the selected saved voice. Preview the result first, then choose Add To Voice Library to store it under `assets/voices/` through the same local Voice Library path as uploaded samples. This creates a new voice whose `filePath`, `contentType`, and `sha256` point at the processed active sample, and includes `processingSteps` metadata for traceability, including every completed stack step and selected preset when one was used. Speaker Separation saves any selected speaker streams as independent voices, each with its own Voice Name and Voice Preset selection, and keeps prior stack steps plus speaker-specific split or trim metadata. Streams within both 120 seconds and the active provider byte cap are saved in full. For longer or larger streams, the backend automatically ranks speech-dense windows and saves the best mono 16 kHz excerpt within both limits, recording a final Prepare Voice processing step. All selected speakers are prepared before any are added, so a failed multi-speaker preparation or save is rolled back as one batch. The Voice Preset options come from `/api/providers.voicePresets`, the same semantic preset source used by normal voice uploads.

Sample Processing shows a browser-observed elapsed timer while the current job runs and keeps the final time visible with the current preview or error. Stacked jobs also expose per-step status so the UI can show which operation is active. Use Abort to cancel a pending or running job. FFmpeg and Demucs subprocesses are stopped when canceled; pyannote and faster-whisper model work is marked canceled immediately and later stack steps are skipped, though a model call already running in a worker thread may finish in the background. Timing is local to the Sample Processing section and is not saved to voice metadata.

Runtime files are written under ignored `storage/sample-processing/`. Staged Process Source Media uploads live under `storage/sample-processing/sources/` until replacement or job creation cleanup. The full staged upload is capped by `MAX_SOURCE_UPLOAD_BYTES`; the selected extracted mono 16 kHz audio fed into a job is capped separately by `MAX_SELECTED_SOURCE_AUDIO_BYTES`, which defaults to the source upload cap. Demucs output folders, diarization transcripts, full generated speaker preview streams, provider-safe speaker excerpts, and intermediate stems are job-local. Full speaker preview streams use the trusted `MAX_SOURCE_UPLOAD_BYTES` cap rather than the smaller provider-facing `MAX_UPLOAD_BYTES`; only the excerpt copied into the Voice Library must fit the provider-facing limit. Heavy model files are runtime data; the Docker stack routes them to ignored `storage/model-cache/`. For offline use, run once while the machine can reach Hugging Face and faster-whisper model storage so the model files are present in the local cache before disconnecting.

## Generate Audio From Subtitles

In **Generate Speech**, choose **Import Subtitles** and select a UTF-8 `.srt` or `.vtt` file. Each cue becomes an editable dialogue row with its original start and end time. Imports replace an existing draft only after confirmation; invalid or empty files leave the draft intact.

- **No character labels:** select one **Source Voice** for the whole file. Row voice overrides are hidden.
- **Character labels:** use `Mia: Hello.` at the start of every cue, or a WebVTT voice span such as `<v Mia>Hello.</v>`. Map each character in **Speaker Voice Mapping**. Use one character per cue. Files mixing labeled and unlabeled cues are rejected.
- **Timing:** the combined recording includes silence before the first cue and between cues. Short speech is padded; speech longer than its window is sped up without changing pitch. Very short windows can sound rushed, so shorten the dialogue or widen the cue. Row previews play the original generated audio; the combined result uses fitted timing. Natural Handoffs does not apply.
- **Editing:** edit spoken text and tuning in the rows. To change timestamps or character labels, open **Script Source**, edit the subtitle source, and choose **Reimport Dialogue**. Reimport creates a new script; generate all rows to rebuild it. Ordinary row regeneration retains the original timing.
- **Limits:** up to 128 KB per file, 500 cues, a one-hour timeline, and the usual 5,000 spoken-character limit. Cues must be ordered and non-overlapping. VTT comments, style/region blocks, cue identifiers, and display settings are ignored; basic formatting tags are removed from spoken text. Unsupported markup and multi-speaker cues produce an error.

Example SRT with one character:

```srt
1
00:00:02,800 --> 00:00:08,000
Mia: Welcome to the team.

2
00:00:08,500 --> 00:00:13,500
Mia: Choose a topic to begin.
```

Remove both `Mia:` prefixes to use a single Source Voice without character mapping. Draft reloads and archived script restoration preserve cue timing. Archived timed scripts expose an editable SRT source reflecting the recorded dialogue.
