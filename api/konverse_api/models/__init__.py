"""Control-plane data model (tenancy is the spine).

These are lightweight Pydantic representations used by the API scaffold and the
in-memory store. They map 1:1 to the SQLAlchemy tables that land in Phase 1 (see
docs/ARCHITECTURE.md §4). Keeping them as Pydantic for now lets the API run without a
database while the schema stabilises.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Role(str, Enum):
    OWNER = "owner"
    ADMIN = "admin"
    MEMBER = "member"


class Tenant(BaseModel):
    id: str
    name: str
    parent_tenant_id: str | None = None  # set for reseller sub-accounts
    max_concurrent_calls: int = 10
    dynamic_concurrency: bool = False
    created_at: datetime = Field(default_factory=_now)


class User(BaseModel):
    id: str
    tenant_id: str
    email: str
    role: Role = Role.MEMBER
    created_at: datetime = Field(default_factory=_now)


class Agent(BaseModel):
    id: str
    tenant_id: str
    name: str
    # The full JSON config the engine consumes (validated against engine AgentConfig).
    config: dict[str, Any]
    created_at: datetime = Field(default_factory=_now)
    updated_at: datetime = Field(default_factory=_now)


class PhoneNumber(BaseModel):
    id: str
    tenant_id: str
    e164: str
    provider: str
    inbound_agent_id: str | None = None
    region: str | None = None


class CallStatus(str, Enum):
    QUEUED = "queued"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"


class Call(BaseModel):
    id: str
    tenant_id: str
    agent_id: str
    direction: str = "inbound"  # inbound | outbound
    status: CallStatus = CallStatus.QUEUED
    duration_seconds: float = 0.0
    raw_cost_usd: Decimal = Decimal("0")
    customer_price_usd: Decimal = Decimal("0")
    p95_turn_ms: float | None = None
    created_at: datetime = Field(default_factory=_now)


class LedgerEntry(BaseModel):
    id: str
    tenant_id: str
    call_id: str
    raw_cost_usd: Decimal
    customer_price_usd: Decimal
    margin_usd: Decimal
    created_at: datetime = Field(default_factory=_now)
