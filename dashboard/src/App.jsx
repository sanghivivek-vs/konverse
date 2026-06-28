import { useEffect, useState } from "react";

// Scaffold shell for the Konverse dashboard. Lists the planned Bolna-style screens
// and shows live provider adapters pulled from the control-plane API, so the app is
// wired end-to-end from day one. Individual screens are built out in Phase 2.

const SCREENS = [
  ["Agent builder", "Visual agent config: prompt, providers, voice, tools, KB"],
  ["My Numbers", "Buy/port numbers, assign inbound agents"],
  ["SIP Trunks", "BYO carrier config"],
  ["Knowledge Base", "Upload docs, build per-agent RAG index"],
  ["Batches", "Outbound campaigns from a CSV with variables"],
  ["Call History", "Calls with status, duration, cost"],
  ["Reports", "Volume, duration, outcome, latency, cost trends"],
  ["Developers", "API keys, webhooks, docs"],
  ["Providers", "Manage/override provider credentials (BYO keys)"],
  ["Billing", "Balance, add funds, usage, reseller sub-accounts"],
];

export default function App() {
  const [providers, setProviders] = useState({});

  useEffect(() => {
    fetch("/v1/providers")
      .then((r) => r.json())
      .then((d) => setProviders(d.providers || {}))
      .catch(() => setProviders({}));
  }, []);

  return (
    <div className="min-h-screen bg-slate-50 text-slate-800">
      <header className="border-b bg-white px-8 py-5">
        <h1 className="text-2xl font-semibold">Konverse</h1>
        <p className="text-sm text-slate-500">AI voice agents — build, deploy, bill.</p>
      </header>

      <main className="mx-auto max-w-5xl px-8 py-10">
        <section className="mb-10">
          <h2 className="mb-4 text-lg font-medium">Screens</h2>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            {SCREENS.map(([title, desc]) => (
              <div key={title} className="rounded-lg border bg-white p-4">
                <div className="font-medium">{title}</div>
                <div className="text-sm text-slate-500">{desc}</div>
              </div>
            ))}
          </div>
        </section>

        <section>
          <h2 className="mb-4 text-lg font-medium">Registered providers (live from API)</h2>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
            {["telephony", "stt", "llm", "tts"].map((layer) => (
              <div key={layer} className="rounded-lg border bg-white p-4">
                <div className="font-medium capitalize">{layer}</div>
                <ul className="mt-1 text-sm text-slate-500">
                  {(providers[layer] || ["—"]).map((p) => (
                    <li key={p}>{p}</li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
        </section>
      </main>
    </div>
  );
}
