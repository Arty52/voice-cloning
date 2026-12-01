# Voice Lab Delivery Roadmap

The agreed feature is an optional **Voice Lab** workflow between **Voices** and **Generate Speech**. It creates reusable engine-backed voices from existing library entries. English and this Apple Silicon Mac are the initial qualification target. The identity-blending listening gate has passed and the implementation is delivered as the layered draft PR stack below.

| PR | Layer | Atomic Commits | Additional Validation |
| --- | --- | --- | --- |
| 1a | Feasibility Engines | Isolated, pinned local engine adapters | Vector math, model/source integrity, offline loading |
| 1b | Feasibility Evaluation | Comparison harness; listening results and roadmap | Actual source-pair grid, transcription diagnostics, human listening gate |
| 2 | Persistence | Versioned voice definitions; Postgres and manifest storage | Migrations, round trips, rollback, reference retention |
| 3 | Native Worker | Lifecycle and capabilities; qualified engine and embedding cache | Offline startup, auth, cancellation, restart, invalidation |
| 4 | DSP | Native acoustic chain; matching browser adapter | Pitch/duration/formant measurements, bypass, clipping, parity |
| 5 | Provider | Remix previews; candidate promotion and bindings | Eligibility, quota errors, expired previews, key/account isolation |
| 6 | API | Preview orchestration; recipe saves and serializers | Stale results, failure cleanup, cancellation, invalid requests |
| 7 | Generation | Single-voice routing; dialogue routing and archive snapshots | Mixed engines, segment regeneration, immutable provenance |
| 8 | Playback | Processed shared playback; reviewed parameter/waveform components | Ownership races, seeking, cleanup, keyboard, browser parity |
| 9 | Shaping UI | Navigation and workspace state; shaping/audition/save | Draft persistence, reset, reload, unavailable states |
| 10 | Creation UI | Two-source blend workflow; remix candidates and docs | Complete journeys, stale previews, compatibility, responsive/accessibility checks |

Each PR uses a branch and draft PR, includes focused tests with its atomic commits, and passes `make check`. Review findings and follow-up discoveries remain in the PR conversation, with valid findings fixed, replied to, and resolved.

## Agreed Behavior

- Shape pitch, formants, brightness, and pace. Initial proposed limits: pitch ±6 semitones, formants ±3 semitones, brightness ±6 dB, pace 0.75–1.25×; validate in the DSP PR.
- Blend two source identities using conditioning-vector weights. Prompted remixing covers style requests on compatible ElevenLabs-backed voices. Local blends keep their local engine.
- Render blend/remix previews explicitly; apply acoustic edits during playback without provider calls. Save new definitions containing engine/model revisions, source fingerprints, settings, and preview references.
- Resolve generation per voice and per dialogue segment. Preserve raw sample semantics, snapshot archive provenance, and reject incompatible settings explicitly.
- Extend existing shared playback ownership and smart-hook/presentational boundaries. Preserve app styling, ports 4340/6420, private runtime storage, and server-side key boundaries.
- Audit Audio/UI before adopting individual controls: its current beta kernel is a maintenance dependency. Keep local sliders when the audit does not justify replacement.

Independent cadence/trait transfer, live microphone conversion, singing, detailed acoustic curves, and new voices from descriptions remain later work. The [feasibility gate](VOICE_BLEND_EVALUATION.md) was completed before persistence and application work began.

The initial Qwen gate has passed: the user accepted two source pairs after listening to the three passages. See [M2 Max Results](benchmarks/VOICE_BLEND_M2_MAX.md). OpenVoice remains an evaluation comparison, not the selected production engine.

## Review Stack

Engine [#218](https://github.com/Arty52/voice-cloning/pull/218) → evaluation [#219](https://github.com/Arty52/voice-cloning/pull/219) → persistence [#220](https://github.com/Arty52/voice-cloning/pull/220) → worker [#221](https://github.com/Arty52/voice-cloning/pull/221) → DSP [#222](https://github.com/Arty52/voice-cloning/pull/222) → remix adapter [#223](https://github.com/Arty52/voice-cloning/pull/223) → preview/save API [#224](https://github.com/Arty52/voice-cloning/pull/224) → generation [#225](https://github.com/Arty52/voice-cloning/pull/225) → playback [#226](https://github.com/Arty52/voice-cloning/pull/226) → shaping workspace [#227](https://github.com/Arty52/voice-cloning/pull/227) → creation workflows [#228](https://github.com/Arty52/voice-cloning/pull/228).

Copilot is requested on every PR, with Codex review authorized as the fallback when Copilot is unavailable. Valid findings are fixed in their originating layer, replied to, and resolved before finalization. Merge only after review findings and validation are complete. See [Voice Lab](VOICE_LAB.md) for the implemented workflow and its limits.

Review status on 2026-11-30 Pacific: Copilot returned substantive reviews on #218–#226 and every inline finding was addressed and resolved. Copilot quota/rate limits prevented the outstanding reviews from completing, so the user authorized Codex as the fallback. Codex completed reviews on all eleven PRs; all ten findings were fixed with atomic commits and regression coverage, replied to, and resolved in their PR threads. Fixes cover evaluation ID collisions, imported recipe references, concurrent worker deletion, archive provenance and file extensions, playback state, repeated saves, inherited acoustics, and remix-save recovery.

Shape playback verification reproduced and fixed silent edited output while the clock advanced: buffered Signalsmith playback requires an unconnected input slot. Real-browser checks now produce audio for initial play, pause/resume, Original/Acoustic Edits switching, and replay. Switching from Blend to Shape also renders successfully after excluding the remembered second source from non-blend requests. Final-stack `make check`: 622 backend tests passed (2 skipped), 802 frontend tests passed, and lint/type checking/build passed.
