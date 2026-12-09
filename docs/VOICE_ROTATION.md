# Automatic Cloud Voice Rotation

Voice Studio keeps character profiles and source samples locally. ElevenLabs voice IDs are temporary cloud residency: when a new character needs a slot, Studio can remove an idle clone that it owns and recreate that character later from its retained source. Rotation is enabled by default and reads the account's actual slot limit, including accounts limited to 10 voices.

## Retention And Replacement Order

Select a character in **Voice Library** and choose **Cloud Retention**:

- **Normal**: eligible for automatic rotation.
- **Prefer To Keep**: eligible only after the available Normal clones have been considered.
- **Never Rotate**: never removed automatically, even when this prevents generation.

Protection does not upload a voice or reserve a slot. Profiles sharing the same source clone use the strongest retention setting. Saved remixes are always protected because their permanent provider identity cannot be recreated from an expired preview. Local Qwen voices do not use ElevenLabs slots.

Within each eligible tier, Studio replaces the least frequently used voice over the latest 30 UTC calendar dates. It counts a successful generation once per run, regardless of segment count; resuming that run does not add another use in that window. Ties use oldest last use, oldest creation, then voice ID. Frequently used characters therefore tend to remain resident.

## What Studio Can Remove

Only source-backed, confirmed Studio-managed instant clones are candidates. Studio rechecks provider ownership, identifying metadata, verification state, source availability, and current retention immediately before deletion. It never automatically removes external voices, permanent remixes, active voices, clones with missing or changed sources, verification-blocked voices, or voices whose ownership is uncertain. Local samples, character profiles, saved tuning, and generated audio are retained.

Existing cached clones are adopted for deletion only when provider metadata confirms ownership and the exact name and description written by the previous Studio cloner. A cache entry alone is not ownership evidence. Recreating a voice can produce a different cloud ID and slightly different output; Never Rotate is appropriate for an identity that must remain resident.

## Jobs, Limits, And Recovery

Jobs using the same ElevenLabs account wait in one queue, including requests made with different keys for that account. Studio groups unfinished segments by effective character/source identity, starting with resident voices, then assembles the audio in the original dialogue order. Completed segments are retained when a later character cannot run.

The **Cost & Quota** panel shows voice slots and voice add/edit operations alongside character quota. These are separate allowances. Studio refreshes limits before preparing a new clone and keeps a conservative local operation count to account for delayed provider counters. If either required limit is unknown or the allowance is exhausted, it stops before deleting anything. Rotation does not remove provider operation limits or verification requirements.

Blocked or interrupted multi-voice jobs offer **Resume Generation**. Resume uses the saved job inputs and the current request key, validates retained audio and unfinished source fingerprints, and generates only unfinished segments. Successful segments retain their original order. A saved dialogue's latest incomplete job can also be recovered after a browser reload. If you edited the script, start a new run to use those edits.

Verification failures appear separately from full slots, exhausted operations, permission errors, and uncertain cloud mutations. Complete verification in ElevenLabs and resume. If a provider mutation's response is lost, Studio reconciles its durable journal against cloud metadata before allowing more mutations. If the result cannot be uniquely confirmed, it stops; inspect the provider state before retrying. A fresh remix candidate must be valid before Studio prepares a slot, and an already-recorded promotion can be recovered without promoting twice.

## Runtime And Configuration

`ELEVENLABS_VOICE_ROTATION_ENABLED=1` enables rotation. Setting it to `0` restores the previous cache-only generation path. The server key remains server-side; browser keys are sent only to the local API and are never written into the ownership registry or job records.

Use a key with speech generation, instant cloning, user/account metadata, and voice read/write permissions. See [ElevenLabs API Keys](https://elevenlabs.io/docs/overview/administration/workspaces/api-keys). Slot counts and usage come from [User Subscription](https://elevenlabs.io/docs/api-reference/user/subscription/get); the operation maximum is also read from [User](https://elevenlabs.io/docs/api-reference/user/get) when absent from the extended subscription response.

The ignored `storage/cloud-voices.json` registry stores confirmed ownership, usage, promotion receipts, and pending mutations independently of disposable `voice-cache.json`. Back it up with the local voice library. Do not clear it to recover capacity or a verification failure. Corrupt or unavailable state disables rotation safely. One backend coordinator holds an operating-system lock for a storage root; additional workers cannot rotate through that root. Run a single API worker for this local application. Cancellation and shutdown drain in-flight provider calls before releasing account leases.

## Validation

`make check` covers policy ordering, cache adoption and external-voice protection, 12 characters in 10 slots, verification, operation exhaustion, ambiguous responses, cancellation, shutdown, grouped output order, source/audio validation on resume, retention controls, and UI recovery. PostgreSQL checks cover the additive retention migration and existing profile round trips.

For an optional manual provider check, use disposable test clones and sufficient operation allowance: generate an interleaved script with more characters than slots, verify output order and local sample preservation, mark one clone Never Rotate and another Prefer To Keep, then generate a new character and inspect the replacement. Live checks create/delete cloud clones and can consume credits and voice operations. Automated tests use fake providers and HTTP fixtures.
