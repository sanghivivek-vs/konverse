"""Konverse hosted API.

The control plane the dashboard and developers talk to. This scaffold wires the agent
and billing routers over an in-memory store; Phase 1 swaps the store for Postgres and
adds tenancy/auth, calls, numbers, KB, campaigns, webhooks, and the websocket bridge
to the orchestration engine.
"""

from __future__ import annotations

from fastapi import FastAPI

from .routers import agents, billing

app = FastAPI(
    title="Konverse API",
    version="0.0.1",
    description="Control plane for the Konverse AI voice-agent platform.",
)

app.include_router(agents.router)
app.include_router(billing.router)


@app.get("/health", tags=["meta"])
def health() -> dict:
    return {"status": "ok", "service": "konverse-api"}


@app.get("/v1/providers", tags=["providers"])
def list_providers() -> dict:
    """The provider adapters the engine currently has registered, by layer."""
    try:
        import konverse_engine.providers.mock  # noqa: F401  (registers adapters)
        from konverse_engine.registry import registered

        by_layer: dict[str, list[str]] = {}
        for layer, name in registered():
            by_layer.setdefault(layer, []).append(name)
        return {"providers": by_layer}
    except Exception:
        return {"providers": {}, "note": "engine package not importable in this env"}
