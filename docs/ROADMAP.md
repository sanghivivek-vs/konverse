# Konverse — Phased delivery plan

The product is large; it ships in phases, each independently demoable. The current
repo lands the **Phase 0 groundwork**: scaffold, agent-config schema, and the
provider-adapter framework that every later phase builds on.

## Phase 0 — Spike  *(groundwork in this repo; live call next)*
One hard-coded agent does a real inbound + outbound call end-to-end
(Twilio + Deepgram + GPT/Claude + Cartesia). **Prove sub-700 ms latency.**
- [x] Monorepo scaffold (engine / api / dashboard / docs)
- [x] Agent JSON config schema (`engine/konverse_engine/config.py`)
- [x] Provider adapter interfaces + registry + fallback chain
- [x] Per-turn instrumentation primitives
- [ ] One concrete adapter per layer wired to a real call (needs provider keys)
- [ ] Measured p50/p95/p99 on a live call

## Phase 1 — Engine + API
JSON-configurable agents, provider adapters with fallback, streaming + barge-in +
end-of-turn, call logging.
- [ ] Concrete adapters: Twilio/Plivo/Exotel, Deepgram/AssemblyAI/Sarvam,
      OpenAI/Anthropic/Gemini via LiteLLM, Cartesia/ElevenLabs/Sarvam
- [ ] Full pipeline with barge-in, interruptible LLM/TTS, graceful degradation
- [ ] FastAPI control plane: agents, calls, call logs; tenancy + auth
- [ ] Postgres schema + migrations

## Phase 2 — Dashboard
- [ ] Agent builder (Agent/LLM/Audio/Engine/Call/Tools/Analytics/Inbound tabs)
- [ ] Live cost-per-minute estimate by component
- [ ] My Numbers, Call History, transcripts + recording playback
- [ ] Test-in-browser

## Phase 3 — Business layer
- [ ] Per-minute metering from real usage; blended cost + markup
- [ ] Prepaid wallet, low-balance warning, auto-stop
- [ ] Concurrency limits; API keys; webhooks

## Phase 4 — Scale features
- [ ] KB/RAG (pgvector, per-agent indexes)
- [ ] Tools / function calling mid-call
- [ ] Batch / outbound campaigns (CSV + variables, schedule)
- [ ] Analytics; reseller sub-accounts; SIP trunks

## Phase 5 — Enterprise
- [ ] Compliance (consent, DNC, TRAI/DLT, PII redaction, audit logs)
- [ ] SSO, SLAs, multi-region, observability/QA + eval tooling
