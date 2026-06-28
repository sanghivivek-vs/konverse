"""Billing endpoints: wallet balance, add funds, per-call cost estimate, settlement.

Settlement turns a completed call's metered usage into a ledger entry and debits the
prepaid wallet — the auditable core of the usage-based business model."""

from __future__ import annotations

import uuid
from decimal import Decimal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..billing.cost import ComponentUsage, PricingPlan, price_call
from ..models import LedgerEntry
from ..store import store

router = APIRouter(prefix="/v1/billing", tags=["billing"])


class AddFunds(BaseModel):
    amount: Decimal


class ComponentIn(BaseModel):
    layer: str
    provider: str
    cost_usd: Decimal


class SettleCall(BaseModel):
    tenant_id: str
    call_id: str
    duration_seconds: float
    components: list[ComponentIn]
    markup_multiplier: Decimal = Decimal("1.5")
    platform_overhead_per_min: Decimal = Decimal("0.01")


@router.get("/wallet/{tenant_id}")
def get_wallet(tenant_id: str) -> dict:
    w = store.wallet(tenant_id)
    return {"tenant_id": w.tenant_id, "balance": w.balance, "currency": w.currency, "is_low": w.is_low}


@router.post("/wallet/{tenant_id}/add-funds")
def add_funds(tenant_id: str, body: AddFunds) -> dict:
    w = store.wallet(tenant_id)
    try:
        balance = w.add_funds(body.amount)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"tenant_id": tenant_id, "balance": balance}


@router.post("/estimate")
def estimate(body: SettleCall) -> dict:
    """Compute the blended cost + customer price without debiting (live cost preview)."""
    cost = _price(body)
    return {
        "raw_cost_usd": cost.raw_cost,
        "platform_overhead_usd": cost.platform_overhead,
        "customer_price_usd": cost.customer_price,
        "margin_usd": cost.margin,
    }


@router.post("/settle")
def settle(body: SettleCall) -> LedgerEntry:
    """Price a completed call, write a ledger entry, and debit the wallet."""
    cost = _price(body)
    entry = LedgerEntry(
        id=f"led_{uuid.uuid4().hex[:12]}",
        tenant_id=body.tenant_id,
        call_id=body.call_id,
        raw_cost_usd=cost.raw_cost,
        customer_price_usd=cost.customer_price,
        margin_usd=cost.margin,
    )
    store.add_ledger(entry)
    store.wallet(body.tenant_id).settle(cost)
    return entry


def _price(body: SettleCall):
    plan = PricingPlan(
        markup_multiplier=body.markup_multiplier,
        platform_overhead_per_min=body.platform_overhead_per_min,
    )
    components = [ComponentUsage(c.layer, c.provider, c.cost_usd) for c in body.components]
    return price_call(body.call_id, body.duration_seconds, components, plan)
