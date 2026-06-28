"""Per-turn latency and cost instrumentation.

Latency is a first-class requirement (target voice-to-voice < 700 ms), so every turn
records the four stage latencies — STT, LLM time-to-first-token, TTS time-to-first-
audio, and total turn — plus the real provider usage/cost. These `TurnMetrics` feed
both billing (the per-call cost ledger) and QA (p50/p95/p99 dashboards + alerting).

The module intentionally has no I/O: it produces plain dataclasses the engine emits to
whatever sink the deployment wires up (the control plane, a metrics pipe, logs).
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from decimal import Decimal


def now_ms() -> float:
    """Monotonic clock in milliseconds — safe for measuring durations."""
    return time.monotonic() * 1000.0


@dataclass
class StageTimer:
    """Times a single stage. `mark()` captures the first-token/first-audio moment."""

    started_ms: float = field(default_factory=now_ms)
    first_byte_ms: float | None = None
    ended_ms: float | None = None

    def mark(self) -> None:
        if self.first_byte_ms is None:
            self.first_byte_ms = now_ms()

    def end(self) -> None:
        self.ended_ms = now_ms()

    @property
    def ttfb_ms(self) -> float | None:
        """Time to first byte (TTFT for LLM, TTFA for TTS)."""
        return None if self.first_byte_ms is None else self.first_byte_ms - self.started_ms

    @property
    def total_ms(self) -> float | None:
        return None if self.ended_ms is None else self.ended_ms - self.started_ms


@dataclass
class ComponentCost:
    """Raw cost for one provider over one turn, with the active provider name."""

    layer: str
    provider: str
    cost_usd: Decimal = Decimal("0")


@dataclass
class TurnMetrics:
    """Everything measured for a single conversational turn."""

    call_id: str
    turn_index: int

    stt_ms: float | None = None  # transcript latency
    llm_ttft_ms: float | None = None  # time to first token
    tts_ttfa_ms: float | None = None  # time to first audio
    total_turn_ms: float | None = None

    # Provider switches that happened this turn (fallbacks), for auditing.
    provider_switches: list[str] = field(default_factory=list)

    costs: list[ComponentCost] = field(default_factory=list)

    @property
    def raw_cost_usd(self) -> Decimal:
        return sum((c.cost_usd for c in self.costs), Decimal("0"))

    def within_budget(self, budget_ms: float = 700.0) -> bool:
        return self.total_turn_ms is not None and self.total_turn_ms <= budget_ms


class LatencyAggregator:
    """Accumulates turn latencies and reports p50/p95/p99 for a call (or globally)."""

    def __init__(self) -> None:
        self._totals: list[float] = []

    def add(self, metrics: TurnMetrics) -> None:
        if metrics.total_turn_ms is not None:
            self._totals.append(metrics.total_turn_ms)

    def percentile(self, p: float) -> float | None:
        if not self._totals:
            return None
        ordered = sorted(self._totals)
        k = max(0, min(len(ordered) - 1, round((p / 100.0) * (len(ordered) - 1))))
        return ordered[k]

    def summary(self) -> dict[str, float | None]:
        return {
            "count": len(self._totals),
            "p50": self.percentile(50),
            "p95": self.percentile(95),
            "p99": self.percentile(99),
        }
