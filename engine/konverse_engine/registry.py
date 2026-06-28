"""Provider registry and fallback chains.

The registry maps `(layer, provider_name)` to an adapter factory. An agent config
names a primary provider plus an ordered list of fallbacks per layer; `build_chain`
turns that selection into a `FallbackChain` that the pipeline uses transparently —
it routes to the primary and fails over on error/timeout, recording each switch.

Concrete adapters self-register with the `@register` decorator at import time, so
adding a vendor never requires touching the pipeline.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from .config import ProviderSelection
from .providers.base import ProviderAdapter

log = logging.getLogger("konverse.registry")

AdapterFactory = Callable[..., ProviderAdapter]

# (layer, name) -> factory
_REGISTRY: dict[tuple[str, str], AdapterFactory] = {}


def register(layer: str, name: str) -> Callable[[AdapterFactory], AdapterFactory]:
    """Class/factory decorator that registers an adapter under (layer, name)."""

    def _wrap(factory: AdapterFactory) -> AdapterFactory:
        key = (layer, name)
        if key in _REGISTRY:
            log.warning("Overriding already-registered adapter %s", key)
        _REGISTRY[key] = factory
        return factory

    return _wrap


def create(layer: str, selection: ProviderSelection, **ctx: Any) -> ProviderAdapter:
    """Instantiate a single adapter from a provider selection.

    `ctx` carries per-call context an adapter may need (credentials resolved by the
    control plane, call id, telephony stream handles, ...).
    """
    key = (layer, selection.provider)
    factory = _REGISTRY.get(key)
    if factory is None:
        raise KeyError(
            f"No adapter registered for layer={layer!r} provider={selection.provider!r}. "
            f"Registered: {sorted(n for (l, n) in _REGISTRY if l == layer)}"
        )
    return factory(model=selection.model, **{**selection.options, **ctx})


class FallbackChain:
    """Routes to a primary adapter, failing over to alternates on error.

    The pipeline calls the chain exactly like a single adapter. When a call raises or
    breaches its latency SLA, the chain advances to the next adapter and re-issues the
    call, emitting an `on_switch` event so the switch shows up in turn instrumentation.
    """

    def __init__(
        self,
        adapters: list[ProviderAdapter],
        on_switch: Callable[[str, str, Exception | None], None] | None = None,
    ) -> None:
        if not adapters:
            raise ValueError("FallbackChain requires at least one adapter")
        self._adapters = adapters
        self._index = 0
        self._on_switch = on_switch

    @property
    def active(self) -> ProviderAdapter:
        return self._adapters[self._index]

    def advance(self, error: Exception | None = None) -> bool:
        """Move to the next adapter. Returns False if none remain."""
        if self._index + 1 >= len(self._adapters):
            return False
        prev = self.active.name
        self._index += 1
        if self._on_switch:
            self._on_switch(prev, self.active.name, error)
        log.warning("Failing over %s -> %s (%s)", prev, self.active.name, error)
        return True

    async def aclose(self) -> None:
        for a in self._adapters:
            await a.aclose()


def build_chain(
    layer: str,
    selection: ProviderSelection,
    on_switch: Callable[[str, str, Exception | None], None] | None = None,
    **ctx: Any,
) -> FallbackChain:
    """Build a FallbackChain for a layer from a selection's primary + fallbacks."""
    adapters = [create(layer, selection, **ctx)]
    for fb in selection.fallbacks:
        try:
            adapters.append(create(layer, fb, **ctx))
        except KeyError as exc:  # a missing fallback shouldn't break the primary
            log.warning("Skipping unregistered fallback for %s: %s", layer, exc)
    return FallbackChain(adapters, on_switch=on_switch)


def registered() -> list[tuple[str, str]]:
    """All registered (layer, name) pairs — handy for diagnostics and the API."""
    return sorted(_REGISTRY)
