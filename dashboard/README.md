# Konverse Dashboard

No-code control plane for Konverse — the React + Tailwind web app where customers build
agents visually, buy numbers, run campaigns, view call logs/analytics, and manage
billing. UX mirrors Bolna.

## Setup

```bash
npm install
npm run dev      # Vite dev server, proxies /v1 to the API at :8000
```

## Screens (Phase 2+)

| Screen            | Purpose |
|-------------------|---------|
| **Agent builder** | Name, agent ID, share link; welcome message with `{variable}` templating, ignore-speech-before-welcome, welcome delay; system prompt canvas with multi-language; tabs: Agent · LLM · Audio · Engine · Call · Tools · Analytics · Inbound; live cost-per-minute by component (Transcriber/LLM/Voice/Telephony/Platform); Test via browser, Get call from agent, Set inbound agent, Chat with agent. |
| **My Numbers**    | Buy/port numbers, assign inbound agents. |
| **SIP Trunks**    | BYO carrier config. |
| **Knowledge Base**| Upload docs, build per-agent RAG index. |
| **Batches**       | Outbound campaigns: upload CSV with variables, schedule, run. |
| **Call History**  | Calls with status, duration, cost. |
| **Reports**       | Volume, duration, outcome, latency, cost trends. |
| **Call detail**   | Full transcript, recording playback, per-turn latency, tool calls, sentiment. |
| **Developers**    | API keys, webhooks, docs. |
| **Providers**     | Manage/override provider credentials (BYO keys). |
| **Workspace/Team**| Members, roles. |
| **Billing**       | Balance, Add funds, usage details, reseller sub-accounts. |

This package is scaffolded; screens are built out in Phase 2 of the roadmap.
