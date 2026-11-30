# Provider Remix Contract

The ElevenLabs adapter follows the provider's [Remix](https://elevenlabs.io/docs/api-reference/text-to-voice/remix) and [Create Voice](https://elevenlabs.io/docs/api-reference/text-to-voice/create) APIs. It first checks voice eligibility, then requests candidates from `POST /v1/text-to-voice/{voice_id}/remix`; saving a chosen candidate promotes it through `POST /v1/text-to-voice`. Preview requests can consume provider credits, and promotion adds a voice to the provider account.

Eligible sources are owned cloned, professional, or generated voices, or voices whose provider metadata explicitly permits mixing. The provider remains the final authority. Remix requests require a 5–1000 character prompt and a 100–1000 character audition script. The initial UI targets English and exposes prompt strength from 0 to 1. Missing voice-generation permission, quota limits, expired candidates, and unavailable voices produce specific sanitized errors.

Candidates expire locally after 30 minutes unless already promoted. They retain a one-way fingerprint of the provider key namespace. Promotion and later speech generation must use that same key namespace; rotating a provider key requires creating a new binding through a fresh remix. Keys are never persisted in candidates, recipes, or responses. Existing server and browser-local key handling stays in the provider boundary.

Transport tests use a mocked provider: eligibility, request fields, candidate decoding, account isolation, expiration, promotion, and sanitized failures. This layer makes no paid live provider calls.
