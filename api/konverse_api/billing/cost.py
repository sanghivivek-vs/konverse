"""Blended cost model and prepaid wallet.

The commercial model is usage-based, per-minute billing. For every call we:

1. Meter real provider usage per component (telephony, STT, LLM, TTS).
2. Blend: sum the raw component costs + a platform overhead -> auditable raw cost.
3. Mark up: apply the plan's markup -> customer price.
4. Settle: debit a prepaid wallet; record raw cost + price + margin so margins stay
   auditable.

This module is pure (no DB / no I/O) so it is trivially testable and can run inside
the engine for live cost-per-minute display or in the API at call settlement.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

CENTS = Decimal("0.0001")  # settle to 4 decimal places (sub-cent precision)


def _q(amount: Decimal) -> Decimal:
    return amount.quantize(CENTS, rounding=ROUND_HALF_UP)


@dataclass
class ComponentUsage:
    """Raw cost contributed by one component of a call (already in USD)."""

    layer: str  # telephony | stt | llm | tts
    provider: str
    cost_usd: Decimal


@dataclass
class PricingPlan:
    """How a tenant's raw cost is turned into a customer price.

    `markup_multiplier` is applied to the blended raw cost (e.g. 1.5 = +50%).
    `platform_overhead_per_min` is a flat per-minute platform fee added to raw cost
    before markup. `min_price_per_min` floors the customer rate.
    """

    markup_multiplier: Decimal = Decimal("1.5")
    platform_overhead_per_min: Decimal = Decimal("0.01")
    min_price_per_min: Decimal = Decimal("0")
    currency: str = "USD"


@dataclass
class CallCost:
    """The settled cost breakdown for a single call — one ledger entry's worth."""

    call_id: str
    duration_seconds: float
    components: list[ComponentUsage] = field(default_factory=list)
    raw_cost: Decimal = Decimal("0")
    platform_overhead: Decimal = Decimal("0")
    customer_price: Decimal = Decimal("0")
    currency: str = "USD"

    @property
    def margin(self) -> Decimal:
        return _q(self.customer_price - self.raw_cost)

    @property
    def billed_minutes(self) -> Decimal:
        # Per-minute billing rounds duration up to the next whole minute.
        secs = Decimal(str(self.duration_seconds))
        return (secs / Decimal(60)).quantize(Decimal("1"), rounding=ROUND_HALF_UP).max(Decimal(1))


def price_call(
    call_id: str,
    duration_seconds: float,
    components: list[ComponentUsage],
    plan: PricingPlan,
) -> CallCost:
    """Blend component costs, add overhead, apply markup -> settled CallCost."""
    raw = sum((c.cost_usd for c in components), Decimal("0"))

    minutes = (Decimal(str(duration_seconds)) / Decimal(60)).max(Decimal(0))
    overhead = plan.platform_overhead_per_min * minutes

    price = (raw + overhead) * plan.markup_multiplier
    floor = plan.min_price_per_min * minutes
    price = price.max(floor)

    return CallCost(
        call_id=call_id,
        duration_seconds=duration_seconds,
        components=components,
        raw_cost=_q(raw),
        platform_overhead=_q(overhead),
        customer_price=_q(price),
        currency=plan.currency,
    )


@dataclass
class Wallet:
    """A prepaid balance with low-balance warning and auto-stop.

    Sub-accounts (resellers) each hold their own wallet but roll usage up to the
    parent; concurrency caps are enforced elsewhere (Redis counters), not here.
    """

    tenant_id: str
    balance: Decimal = Decimal("0")
    low_balance_threshold: Decimal = Decimal("5")
    currency: str = "USD"

    def add_funds(self, amount: Decimal) -> Decimal:
        if amount <= 0:
            raise ValueError("Top-up amount must be positive")
        self.balance = _q(self.balance + amount)
        return self.balance

    @property
    def is_low(self) -> bool:
        return self.balance <= self.low_balance_threshold

    def can_start_call(self, est_price_per_min: Decimal) -> bool:
        """Auto-stop guard: refuse a new call if even one minute can't be afforded."""
        return self.balance >= est_price_per_min

    def settle(self, cost: CallCost) -> Decimal:
        """Debit a completed call's price. Balance may go to (but not below) zero."""
        self.balance = _q(self.balance - cost.customer_price)
        if self.balance < 0:
            self.balance = Decimal("0")
        return self.balance
