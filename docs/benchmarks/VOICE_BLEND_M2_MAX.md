# Voice Blend Qualification On M2 Max

The initial local comparison used an Apple M2 Max with 96 GB unified memory. Each engine rendered three source pairs, three English passages, and five blend ratios (45 clips per engine). Five distinct local source files were used. Source names, samples, generated audio, transcripts, raw reports, and listening feedback remain in ignored runtime storage.

| Measurement | Qwen MLX | OpenVoice V2 |
| --- | ---: | ---: |
| Successful Renders | 45 / 45 | 45 / 45 |
| Invalid, Silent, Or Clipped Renders | 0 | 0 |
| Warm Median Render Time | 3.69 s | 1.98 s |
| Warm P95 Render Time | 4.51 s | 2.28 s |
| Warm P95 Real-Time Factor | 0.44 | 0.25 |
| Process Peak RSS | 4.99 GB | 2.63 GB |
| Transcribed Clips | 45 / 45 | 45 / 45 |
| Diagnostic Word Error Rate | 2.53% | 3.63% |

The user accepted Qwen blends for the two requested pairs across the three passages in the local audition. That clears the identity-blending gate for the initial English workflow. The third pair has no listening acceptance, and OpenVoice has no accepted listening review. Automated transcription is diagnostic; it does not establish naturalness, speaker identity, or quality outside this corpus.

Model revisions and dependency locks are recorded in the evaluation package. The allowlisted [Aggregate Results](voice-blend-m2-max.json) contain no source identifiers, paths, text, or hashes. Run fingerprints preserve the code and input provenance at synthesis time; later report presentation changes do not rewrite those fingerprints.

Validation: 37 focused evaluation tests; `make check` passed with 516 backend tests (2 skipped), 767 frontend tests, lint, and production build. Chrome checked both engines' audio decoding, playback exclusivity, pair/passage switching, feedback state, and local feedback export. The existing bundle-size advisory remains. No paid provider calls were made.
