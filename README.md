# Konverse

Multi-tenant SaaS platform for building, deploying, and billing **AI voice agents**
that make and receive phone calls.

Konverse wires **Speech-to-Text → LLM → Text-to-Speech** together in real time over
websockets and drives live PSTN/SIP calls with a **voice-to-voice latency budget under
700 ms**. Non-technical customers build agents visually; developers drive everything
through a REST + websocket API; the business runs on usage-based, per-minute billing
with a per-call cost ledger and reseller sub-accounts.

```
Caller (PSTN/SIP)
   │  audio stream (websocket / media stream)
   ▼
Telephony layer (Twilio / Plivo / Exotel / Vonage / SIP BYO)
   │  raw audio frames
   ▼
ORCHESTRATION ENGINE  (the hot path)
   - VAD + end-of-turn detection
   - barge-in / interruption handling
   - streaming STT  ──► partial transcripts
   - context assembly + LLM (streaming tokens)
   - streaming TTS  ──► audio chunks back out
   - tool / function-call execution mid-call
   - per-turn latency + cost instrumentation
   ▼
Control plane (API + DB + dashboard)
   agents · numbers · campaigns · KB/RAG · call logs · transcripts ·
   recordings · analytics · billing/metering · tenancy
```

## Repository layout

| Path          | What it is                                                                 |
|---------------|---------------------------------------------------------------------------|
| `engine/`     | The real-time orchestration engine (the hot path). Python + asyncio.      |
| `api/`        | FastAPI control plane: agents, calls, billing, tenancy, webhooks.         |
| `dashboard/`  | No-code React + Tailwind web app (the Bolna-style builder).               |
| `docs/`       | Architecture, the agent-config schema, and the phased roadmap.            |

## Core principles

1. **Provider-registry / adapter pattern** — telephony, STT, LLM, TTS are all pluggable
   behind a common interface. Never hard-code a vendor on the hot path.
2. **Primary + fallback chains** per layer — auto-failover on latency spikes, error
   rates, or vendor outages; optional A/B traffic splitting.
3. **Agent = JSON config** — prompt, welcome, languages, provider+model per layer,
   voice, call settings, tools, KB refs. The engine consumes this config.
4. **Streaming everything** — partial STT, streaming LLM tokens, chunked TTS audio all
   overlap. Never wait for a full turn.
5. **Latency is a first-class requirement** — instrument every turn (STT latency, LLM
   TTFT, TTS TTFA, total turn) at p50/p95/p99.
6. **Billing is the product** — per-minute metering from real provider usage → blended
   cost + markup → customer price, against a prepaid balance, with an auditable
   per-call cost ledger.

## Quick start (local)

```bash
docker compose up -d            # Postgres + pgvector + Redis
cd api    && pip install -e .   # control plane
cd engine && pip install -e .   # orchestration engine
cd dashboard && npm install     # dashboard
```

See [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) for the full design and
[`docs/ROADMAP.md`](docs/ROADMAP.md) for the phased delivery plan.

## Status

Phase 0 groundwork: monorepo scaffold, agent-config schema, and the pluggable
provider-adapter framework (registry + fallback). See the roadmap for what's next.
