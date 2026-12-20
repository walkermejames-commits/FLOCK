# Phone bridge (closed review)
Run from the checkout on MSI:
    py -3 -B -m flock_app phone status
    py -3 -B -m flock_app phone review

The review loopback runs only in process: it queues an AI-identifying typed greeting, clears it on interruption and refuses use after stop. It does not pick up a phone, render voice, capture a microphone, open a browser call, record, or store transcripts. No external endpoint, provider, API key or fare is configured. The eventual low-cost default is a local/in-app media path with no telephone carrier; real browser audio, timing, and permissions are a separate milestone.

The voice seam is separate from the call transport. A local Voice Studio adapter must use a verified MSI-only loopback interface, not a cloud URL; an approved preset ID is required and no reference recordings should leave MSI. An absent service, denied preset or failed synthesis does not select a substitute voice or provider. The review injects a fixture in tests only; no Voice Studio endpoint or personal preset has been exercised.

Possible adapters: Twilio and generic SIP with an owned account/carrier are planned. Telnyx and Vonage are later candidates. None is supported yet; do not infer any free trial or free telephone rates. Keep carrier cost separate from local voice. A future Twilio bidirectional Media Streams adapter needs WSS with Twilio request signature validation and base64-encoded raw mono audio/x-mulaw at 8000 Hz without container headers. Implement clear/mark and stop handling before a carrier test. See https://www.twilio.com/docs/voice/media-streams and https://www.twilio.com/docs/voice/media-streams/websocket-messages.

Future external self-test: render exact carrier, verified owner-controlled destination, approved voice preset, purpose, limit, no recording, and maximum charge (currently zero only) before asking for fresh approval. The gate binds one in-memory approval to this exact request for two minutes, invalidates it on an attempt and refuses live calls even with approval in this build. It is not a provider integration, ownership verifier or owner authentication screen. Do not enable outbound/inbound carrier connections until an authenticated owner workflow, cancellation, cost controls, current terms and an explicit pilot approval are in place. Never silently upgrade a local path to a paid carrier.

On MSI the audited Voice Studio installation's health URL is loopback port 3900. Explicitly request its read-only status with:
    py -3 -B -m flock_app phone voice-status
An unreachable response reports the service unreachable, not an absent installation. A compatible health reply only proves the service responded; it never enables synthesis or proves an exact personal voice is loaded. Synthesis stays blocked until the service can guarantee no fallback for an absent/deleted profile.
