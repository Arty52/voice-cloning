# Architecture Standards

Voice Clone Lab is a small local app, but changes should still keep clear boundaries between transport, state, and presentation. Public-repo safety is part of the architecture: provider keys stay local to `.env` or browser storage, generated/runtime assets stay out of git, and UI code talks only to the local API.

## Project Shape

- `backend/src/voice_cloning/` contains the FastAPI app, provider adapters, provider registry, local voice library, cache, and configuration. As backend workflows grow, route handlers should split toward service modules and serializer helpers instead of accumulating orchestration in one route file.
- `frontend/src/` contains the Vite React app, UI components, recorder/storage helpers, and shared utilities. As frontend workflows grow, data loading and mutations should split toward feature hooks and API helpers instead of accumulating in `App.tsx`.
- `assets/voices/` is local user-provided voice input. Track only documentation/placeholders. Active sample files are the provider-facing clone inputs; optional originals under `assets/voices/sources/` are local-only traceability files.
- `storage/` is runtime output/cache data. Do not commit generated audio or provider cache files.

## Backend Boundaries

- API route modules should stay thin. They parse HTTP inputs, call services, and map domain/client failures to HTTP responses.
- Service modules own orchestration, such as selecting a local voice, using the clone cache, calling the active provider contract, and assembling domain results.
- Provider adapter modules own third-party HTTP details, provider key resolution, provider-specific tuning metadata, setting normalization, error sanitization, and conversion from provider payloads into internal dataclasses.
- `ProviderRegistry` owns provider lookup and default-provider selection. Routes should resolve providers through the registry instead of importing concrete provider adapters.
- Serializer modules own public API response shapes and headers. Preserve route paths, request fields, response fields, and headers unless a change explicitly updates the API contract.
- Provider key material must never appear in serialized responses. Browser-provided keys may be accepted through explicit request headers, resolved in routes/services, and passed to clients for that request only.
- Domain helpers should not import FastAPI unless they are specifically route or request/file-upload adapters.
- Voice asset APIs must keep `filePath`, `contentType`, and `sha256` pointed at the active provider sample. Any retained original source file is metadata only and must not be used for provider cloning unless a later explicit workflow promotes a new excerpt.
- `VoiceLibrary` owns local voice asset persistence, including `voicePresetId`. Without `DATABASE_URL`, the manifest-backed implementation under ignored `assets/voices/` remains the source of truth and normalizes missing or invalid preset ids to `standardNarration` before writing.
- When `DATABASE_URL` is configured, `create_app()` selects the PostgreSQL-backed voice library through the factory. It preserves the same route/service contract, imports existing `voices.json` entries idempotently, and keeps sample files under `VOICE_ASSETS_DIR`.
- Keep voice persistence behind the `VoiceLibrary` API and route/service contract. Frontend request shapes and provider adapter contracts must not depend on whether the backing store is manifest or Postgres.
- PostgreSQL access belongs behind repository and unit-of-work boundaries under `voice_cloning.persistence`. FastAPI routes should not import SQLAlchemy models or sessions directly.
- Server-side file stores must use configured backend roots such as `VOICE_ASSETS_DIR` and `GENERATED_AUDIO_STORAGE_DIR`. Resolve stored relative paths under those roots, create roots on startup, and never accept arbitrary filesystem paths from frontend requests.
- Database rows and local files must be created and deleted with an explicit consistency strategy: stage files before database insert, clean staged files on database failure, roll back database work on file failure, and add reconciliation tests when a route starts mutating both.
- Sample-processing routes should stay behind `SampleProcessingService`. The service owns job state, source selection, result path safety, assignment updates, and saving processed results through `VoiceLibrary`; processor adapters own external tool execution such as Demucs, FFmpeg, and diarization engines. Runtime job data belongs under ignored `storage/sample-processing/`.
- Multi-voice speech generation should stay behind `SpeechJobService`. The service owns speech job state, segment validation, provider/cache orchestration through the existing single-segment speech service, cancellation, segment regeneration, and final audio assembly. Runtime speech job data belongs under ignored `storage/speech-jobs/`.
- Voice Lab previews and saves stay behind `VoiceLabService`, with versioned definitions in `VoiceLibrary`, private preview state under `storage/voice-lab/`, and shared identity routing in `RecipeRenderer`. Source fingerprints are checked before rendering and saving. Derived preview audio is an audition artifact, never a provider clone source. Provider candidate promotion records its binding before local save; an ambiguous promotion is not automatically repeated. The optional authenticated native worker owns Qwen and acoustic processing; the API sends bounded audio bytes, never browser-supplied paths.

## Frontend Boundaries

- Smart containers and hooks own data loading, mutations, browser APIs, localStorage/IndexedDB access, side effects, and derived state.
- Dumb UI components receive props, render markup, and emit callbacks. They should not call `fetch`, read local storage directly, access IndexedDB directly, or contain business workflow branching.
- API helpers own `/api/*` request construction, error parsing, and response/header parsing.
- Hooks should be feature scoped: provider keys, voice library, metadata, generated audio storage, speech generation, recording/upload flow, and dialogs are separate responsibilities.
- `useVoiceStudioController` is the app orchestration boundary. It composes feature hooks, exposes derived workflow state, and keeps `App.tsx` focused on wiring section pages.
- `workflow-sections.ts` owns top-level section ids, group placement, labels, icons, stable hash fragments, and status derivation. Add future parent workflow areas or standalone features there only when the existing sections no longer fit.
- `useWorkflowNavigation` owns hash-backed active-section state. The app intentionally uses stable hash sections instead of React Router for this local single-page workflow.
- `VoiceStudioShell` owns the grouped desktop sidebar, mobile sheet navigation, active section header, and status badges; `StudioOverviewPanel` mirrors its Workflow and Features grouping. Section page components stay mounted and are hidden when inactive so local form, upload, preview, provider-key, archive, and in-flight generation state survives navigation.
- Speech-generation hooks own browser-observed operational metadata such as `generationElapsedMs`. Treat this as user-perceived request duration, measured from the browser before the local API request until the generated audio blob is received; do not require providers to return equivalent timing metadata.
- Transcript timing diagnostics follow the local-only, privacy-minimized contract in [TRANSCRIPT_TIMING_DIAGNOSTICS.md](TRANSCRIPT_TIMING_DIAGNOSTICS.md). Keep estimate inputs, lifecycle instrumentation, bounded retention, and storage validation outside presentational components. The current range is an uncalibrated file-size heuristic, not a duration-derived promise; retained estimate and terminal elapsed values exist to measure heuristic error and investigate variability before any explicit retuning decision.
- Provider-specific tuning controls, presets, defaults, and source links come from `/api/providers`. Frontend UI should render those descriptors generically instead of hardcoding provider-specific tuning constants.
- Provider-independent voice presets come from `/api/providers` as top-level `voicePresets`. A selected voice's `voicePresetId` initializes saved Voice Tuning through the active provider preset whose `voicePresetId` matches. If no active provider preset is mapped to that semantic id, the frontend falls back to provider `defaultValues`. Saved tuning belongs with voice selection, stays collapsed until opened, uses local draft state until confirmed Save Voice Tuning, offers Reset Changes back to saved voice metadata, and persists through the existing voice PATCH path. User-managed tuning presets are separate editable records from `/api/voice-tuning-presets` when persistence is configured, with browser-local fallback only for no-DB transition mode. Generate Speech keeps only contextual row or segment overrides, while generated-audio metadata snapshots any selected user preset so later preset edits do not rewrite archive provenance.
- Provider-specific sample limits come from `/api/providers`. Frontend upload/crop flows should use those limits to prepare active samples before calling `/api/voices`.
- Add Voice and range-oriented Sample Processing UI belong under the `Prepare Audio` parent area behind a lightweight workflow chooser. The first-class `Transcript` section belongs under the standalone `Features` group and is a separate full-file diarization consumer of the same backend job contract, not a voice-synthesis workflow step. `useTranscriptWorkflow` owns its latest-job pointer, reload restoration, polling, cancellation, and elapsed state; `useSpeakerTranscript` and `SpeakerTranscriptWorkspace` remain shared with Prepare Audio for names, turn assignment, corrections, exports, and selected-speaker saves. Keep these feature hooks responsible for `/api/sample-processing/*` calls while panel components stay presentational.
- Multi-voice or section-based text generation should extend the `Generate Speech` parent area. Keep the parent label generic enough that future generation modes can fit without renaming the top-level workflow.
- Browser audio-window utilities own decode, clamping, and active excerpt generation. They should produce provider-facing excerpts without server-side ffmpeg, while upload hooks decide whether to include the local-only original source file.
- Shared constants, types, and formatters belong outside feature components so tests and future features can reuse them without importing a giant app file.

## Split Before Monolith

- Add a new file or feature folder when a change combines state, side effects, and UI rendering.
- Do not let `App.tsx`, a route module, or a service module become the default destination for unrelated logic.
- If a file starts owning multiple workflows, split by architectural responsibility first, then by visual component only where that improves readability.
- Prefer a small explicit prop surface over importing a container hook inside a presentational component.

## Testing Expectations

- Backend changes must keep API contract coverage for routes and add focused tests for service or serializer behavior when logic moves out of routes.
- Provider changes must include tests for lookup, key fallback, clone cache namespace, unavailable metadata, setting validation, and sanitized provider errors.
- Frontend changes must keep user-behavior coverage with Testing Library and add focused tests for hooks/utilities when logic moves out of `App.tsx`.
- Run `make check` before publishing a branch. `make smoke-live` remains optional because it calls ElevenLabs and can consume credits.
- When visible UI text changes, update tests that query by accessible names and keep the project casing rules from `CONTRIBUTING.md`.

## Provider Extensions

Use [ADDING_PROVIDER.md](ADDING_PROVIDER.md) for the contributor checklist. A provider addition should generally be an adapter, registry wiring, tests, and docs. Do not spread provider-specific request payloads, tuning semantics, or secret handling into route handlers or frontend components.

Providers may expose their own tuning preset ids and values, but semantic voice preset assignments stay provider-independent. When a provider has an equivalent preset, map it with `voicePresetId` instead of teaching frontend code to understand that provider's preset naming.


## Cloud Voice Residency

`CloudVoiceCoordinator` owns account queues, active-call leases, quota preparation, and mutation reconciliation. `CloudVoiceStore` persists ownership and operation journals independently of the disposable clone cache, while `cloud_voice_policy` ranks only eligible source-backed clones. The ElevenLabs management adapter owns account identity, inventory pagination, deletion, and provider error classification. Local voice IDs and sample hashes remain the stable identity; provider IDs are replaceable residency.

Speech scheduling groups pending segments by effective source identity and preserves canonical order for final assembly. Job persistence includes source fingerprints, a stable usage-run ID, and distinct cloud error codes. Resume validates retained audio and unfinished sources before any provider call. FastAPI routes only expose the service operations; frontend hooks own recovery and request keys, and the retention/status components remain presentational. See [Automatic Cloud Voice Rotation](VOICE_ROTATION.md) for policy and recovery behavior.
