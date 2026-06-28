# Konverse — Architecture

This document describes how Konverse is put together: the three layers, the hot
path, the adapter framework, the data model, and how latency and billing are
instrumented. It is the reference that the code in `engine/`, `api/`, and
`dashboard/` implements.

## 1. The three layers

```
┌─────────────┐     ┌──────────────────────────┐     ┌──────────────────────┐
│  Dashboard  │ ──► │   Hosted API (FastAPI)    │ ──► │  Orchestration engine │
│ React+TW    │ REST│  control plane + tenancy  │ cfg │  the real-time hot path│
└─────────────┘  WS └──────────────────────────┘     └──────────────────────┘
        ▲                       │                                 │
        └───────── analytics ───┘                 audio (PSTN/SIP via telephony)
```

- **Orchestration engine** (`engine/`) — the only latency-critical component. It owns a
  single live call: it pulls audio frames from the telephony media stream, runs
  VAD/end-of-turn, streams STT → LLM → TTS, handles barge-in, executes tools mid-call,
  and emits per-turn latency + cost events. It is stateless beyond the call it holds, so
  it scales horizontally — one worker handles N concurrent calls bounded by CPU/IO.
- **Hosted API** (`api/`) — the control plane. CRUD for agents, numbers, campaigns, KB,
  call logs, providers, teams; tenancy + RBAC; billing/metering; webhooks. It hands the
  engine a resolved agent JSON config when a call starts and consumes the engine's
  per-call cost ledger when a call ends.
- **Dashboard** (`dashboard/`) — the no-code surface. Talks only to the API.

## 2. The hot path (per-turn loop)

For each conversational turn the engine runs this pipeline, with every stage
**streaming and overlapping** — no stage waits for the previous one to fully finish:

```
audio frames ─► VAD / end-of-turn ─► STT (partials) ─► context assembly ─►
LLM (streaming tokens) ─► TTS (audio chunks) ─► back to caller
                                   ▲                       │
                                   └──── barge-in: caller speaks → cancel ───┘
```

Required behaviours (implemented against the interfaces in
`engine/konverse_engine/providers/base.py`):

| Behaviour            | Where                          | Notes |
|----------------------|--------------------------------|-------|
| End-of-turn / VAD    | `vad.py`                       | Detect real stop-of-speech, not just a pause. Drives responsiveness most. |
| Barge-in             | `pipeline.py`                  | Caller speaks while agent talks → stop TTS immediately, cancel LLM, re-listen. |
| Interruptible gen    | `pipeline.py` + adapters       | In-flight LLM/TTS cancel cleanly via `asyncio` cancellation. |
| Tool calls mid-call  | `pipeline.py` + `tools.py`     | LLM emits a function call → execute → feed result into the next utterance. |
| Graceful degradation | `pipeline.py` + `registry.py`  | Filler audio while waiting; fallback provider on failure; clean teardown. |
| Instrumentation      | `instrumentation.py`           | STT latency, LLM TTFT, TTS TTFA, total turn, per-provider cost per turn. |

## 3. Provider adapter framework

Every external dependency on the hot path sits behind a common streaming interface so
it can be swapped per agent (and failed over) without touching the pipeline. The four
interfaces (`providers/base.py`):

- `TelephonyAdapter` — inbound/outbound calls, number provisioning, media stream
  in/out, recording, DTMF, region routing.
- `STTAdapter` — streaming transcribe; yields partial + final transcripts with
  timestamps; reports end-of-turn confidence.
- `LLMAdapter` — streaming chat completion with tool-calling; reports time-to-first-token.
- `TTSAdapter` — streaming synthesize; yields audio chunks; reports time-to-first-audio.

Each adapter also implements `estimate_cost(usage) -> Decimal` so the billing ledger
can be assembled from real usage.

### Registry + fallback chains

`registry.py` holds a `ProviderRegistry` that maps `(layer, provider_name)` → adapter
factory. An agent config names a **primary** and an ordered list of **fallbacks** per
layer. `FallbackChain` wraps them: it routes to the primary, and on latency-SLA breach,
error, or timeout it fails over to the next adapter, recording the switch as a turn
event. Optional **traffic splitting** routes a configurable % of calls to an alternate
provider for A/B evaluation.

### Speech-to-speech mode (optional)

An agent may instead select a single-model S2S pipeline (e.g. OpenAI Realtime). The
engine swaps the STT→LLM→TTS chain for one `SpeechToSpeechAdapter`. Lower latency, but
no intermediate transcript to audit — surfaced as a per-agent trade-off.

## 4. Data model (control plane)

Tenancy is the spine. `Tenant` (workspace) → optional `SubAccount` (reseller) → `User`
(with RBAC role). Everything else hangs off a tenant:

```
Tenant ─┬─ SubAccount (reseller, concurrency caps, rolled-up billing)
        ├─ User (role: owner/admin/member, audit-logged)
        ├─ Agent (JSON config: prompt, providers, voice, tools, KB refs)
        ├─ PhoneNumber (DID, provider, assigned inbound agent)
        ├─ SipTrunk (BYO carrier)
        ├─ KnowledgeBase (docs + pgvector index, per agent)
        ├─ Campaign / Batch (CSV list + variables, schedule)
        ├─ Call ─── CallTurn[] (per-turn latency + cost)
        │      └── Recording, Transcript
        ├─ ProviderCredential (BYO keys, encrypted)
        ├─ ApiKey / Webhook
        └─ Billing: Wallet (prepaid balance) ─ LedgerEntry[] ─ Invoice[]
```

See `api/konverse_api/models/` for the SQLAlchemy definitions.

## 5. Billing & metering

The business model is per-minute, usage-based, prepaid. Pipeline:

1. **Meter** — every `CallTurn` records real provider usage (STT seconds, LLM tokens,
   TTS characters, telephony seconds).
2. **Blend** — at call end, sum component costs via each adapter's `estimate_cost`:
   `telephony + STT + LLM + TTS + platform_overhead`. This is the auditable raw cost.
3. **Mark up** — apply the tenant/plan markup → customer price per minute → call total.
4. **Settle** — debit the prepaid `Wallet`; write a `LedgerEntry` (raw cost + price +
   margin). Low-balance warning + auto-stop when the wallet would go negative.
5. **Roll up** — sub-account usage rolls into the parent tenant's invoice; per-sub-account
   concurrency caps enforced via Redis counters.

The per-call cost ledger keeps margins auditable end to end. See
`api/konverse_api/billing/`.

## 6. Latency budget

Target voice-to-voice **< 700 ms**, treated as a first-class, measured requirement:

| Stage           | Budget        |
|-----------------|---------------|
| STT             | ~200–300 ms   |
| LLM (TTFT)      | ~100–300 ms   |
| TTS (TTFA)      | ~40–200 ms    |
| Orchestration   | ~50–100 ms    |

`instrumentation.py` records each stage per turn and exposes p50/p95/p99 to the
analytics screens and alerting. Deployments run websocket workers in regions near the
telephony POPs to keep network hops small.

## 7. Supporting systems

- **RAG** — pgvector (or Qdrant/Pinecone via adapter) with per-agent indexes; chunk +
  retrieve + inject into LLM context.
- **Storage** — S3-compatible object store for recordings/transcripts, retention policy,
  signed URLs.
- **Events/webhooks** — call started/ended, transcript ready, tool invoked, billing
  events.
- **Observability** — call-level dashboards, latency percentiles, failure alerting.
- **Compliance** — consent/recording disclosure, DNC handling, TRAI/DLT for India
  outbound, PII redaction in transcripts, RBAC + audit logs, SOC2/HIPAA/GDPR posture.

## 8. Tech stack

| Concern            | Choice                                            |
|--------------------|---------------------------------------------------|
| Engine             | Python `asyncio`, websockets throughout           |
| Real-time transport| LiveKit (WebRTC) or direct telephony media streams|
| API                | FastAPI                                            |
| Queue / state      | Redis (+ Celery / stream broker)                  |
| DB                 | Postgres + pgvector                               |
| Dashboard          | React + Tailwind                                  |
| Infra              | Containerised, autoscaling WS workers, low-latency regions |
