"""In-memory store for the API scaffold.

A stand-in for the Postgres-backed repositories that land in Phase 1. It keeps the
API runnable and testable today without a database. The interface (get/list/put per
entity, scoped by tenant) is intentionally close to what the real repository layer
will expose.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from .billing.cost import Wallet
from .models import Agent, Call, LedgerEntry, Tenant


class Store:
    def __init__(self) -> None:
        self.tenants: dict[str, Tenant] = {}
        self.agents: dict[str, Agent] = {}
        self.calls: dict[str, Call] = {}
        self.ledger: dict[str, list[LedgerEntry]] = defaultdict(list)
        self.wallets: dict[str, Wallet] = {}

    # tenants ----------------------------------------------------------------
    def put_tenant(self, t: Tenant) -> Tenant:
        self.tenants[t.id] = t
        self.wallets.setdefault(t.id, Wallet(tenant_id=t.id))
        return t

    # agents -----------------------------------------------------------------
    def put_agent(self, a: Agent) -> Agent:
        self.agents[a.id] = a
        return a

    def list_agents(self, tenant_id: str) -> list[Agent]:
        return [a for a in self.agents.values() if a.tenant_id == tenant_id]

    # calls ------------------------------------------------------------------
    def put_call(self, c: Call) -> Call:
        self.calls[c.id] = c
        return c

    def list_calls(self, tenant_id: str) -> list[Call]:
        return [c for c in self.calls.values() if c.tenant_id == tenant_id]

    # billing ----------------------------------------------------------------
    def wallet(self, tenant_id: str) -> Wallet:
        return self.wallets.setdefault(tenant_id, Wallet(tenant_id=tenant_id))

    def add_ledger(self, entry: LedgerEntry) -> LedgerEntry:
        self.ledger[entry.tenant_id].append(entry)
        return entry


# Process-wide store for the scaffold.
store = Store()
