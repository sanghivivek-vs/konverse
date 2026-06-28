"""Common provider interfaces for the hot path.

Every external dependency the engine touches mid-call — telephony, STT, LLM, TTS —
sits behind one of these streaming interfaces. The pipeline only ever talks to these
abstract types, never a concrete vendor, so providers are swappable per agent and can
be failed over (see `registry.FallbackChain`). Each adapter also reports the real
usage needed to bill the call (see `estimate_cost`).

All streaming methods are async generators so partial STT, streaming LLM tokens, and
chunked TTS audio overlap rather than waiting on full turns.
"""

from __future__ import annotations

import abc
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any


# --------------------------------------------------------------------------- #
# Shared value types
# --------------------------------------------------------------------------- #
@dataclass
class AudioChunk:
    """A chunk of PCM/encoded audio with its encoding and sample rate."""

    data: bytes
    sample_rate: int = 8000
    encoding: str = "mulaw"  # telephony default; "pcm_s16le" for wideband


@dataclass
class Transcript:
    """A partial or final STT result for the current caller turn."""

    text: str
    is_final: bool
    # Confidence that the caller has *finished* their turn (end-of-turn signal).
    end_of_turn_confidence: float = 0.0
    language: str | None = None
    started_at: float | None = None
    received_at: float | None = None


@dataclass
class ToolCall:
    """A function the LLM wants the engine to execute mid-call."""

    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class LLMDelta:
    """A streamed piece of an LLM response: text token(s) and/or a tool call."""

    text: str = ""
    tool_call: ToolCall | None = None
    is_final: bool = False


@dataclass
class Usage:
    """Real, metered usage for one provider over one turn (feeds the cost ledger)."""

    seconds: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0
    characters: int = 0
    extra: dict[str, Any] = field(default_factory=dict)


# --------------------------------------------------------------------------- #
# Base adapter
# --------------------------------------------------------------------------- #
class ProviderAdapter(abc.ABC):
    """Base for all adapters. `name` is the key it registers under."""

    layer: str = ""
    name: str = ""

    def __init__(self, model: str | None = None, **options: Any) -> None:
        self.model = model
        self.options = options

    @abc.abstractmethod
    def estimate_cost(self, usage: Usage) -> Decimal:
        """Raw provider cost for the given usage, in USD. Used by the billing ledger."""

    async def aclose(self) -> None:
        """Release any held resources (sockets, sessions). Override as needed."""


# --------------------------------------------------------------------------- #
# Telephony
# --------------------------------------------------------------------------- #
class TelephonyAdapter(ProviderAdapter):
    """Inbound/outbound calls, number provisioning, media stream, recording, DTMF."""

    layer = "telephony"

    @abc.abstractmethod
    async def media_in(self) -> AsyncIterator[AudioChunk]:
        """Yield inbound audio frames from the caller."""
        raise NotImplementedError
        yield  # pragma: no cover

    @abc.abstractmethod
    async def media_out(self, chunk: AudioChunk) -> None:
        """Send a chunk of agent audio to the caller."""

    @abc.abstractmethod
    async def stop_playback(self) -> None:
        """Flush queued outbound audio immediately (used for barge-in)."""

    async def send_dtmf(self, digits: str) -> None:  # optional
        raise NotImplementedError


# --------------------------------------------------------------------------- #
# Speech-to-Text
# --------------------------------------------------------------------------- #
class STTAdapter(ProviderAdapter):
    """Streaming transcription with end-of-turn signalling."""

    layer = "stt"

    @abc.abstractmethod
    async def transcribe(
        self, audio: AsyncIterator[AudioChunk]
    ) -> AsyncIterator[Transcript]:
        """Consume audio frames, yield partial then final transcripts."""
        raise NotImplementedError
        yield  # pragma: no cover


# --------------------------------------------------------------------------- #
# LLM
# --------------------------------------------------------------------------- #
class LLMAdapter(ProviderAdapter):
    """Streaming chat completion with tool-calling. Optimised for time-to-first-token."""

    layer = "llm"

    @abc.abstractmethod
    async def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        **kwargs: Any,
    ) -> AsyncIterator[LLMDelta]:
        """Stream the response as deltas (text tokens and/or tool calls)."""
        raise NotImplementedError
        yield  # pragma: no cover


# --------------------------------------------------------------------------- #
# Text-to-Speech
# --------------------------------------------------------------------------- #
class TTSAdapter(ProviderAdapter):
    """Streaming synthesis. Optimised for time-to-first-audio (< ~150-200 ms)."""

    layer = "tts"

    @abc.abstractmethod
    async def synthesize(
        self, text: AsyncIterator[str] | str
    ) -> AsyncIterator[AudioChunk]:
        """Yield audio chunks as the text streams in."""
        raise NotImplementedError
        yield  # pragma: no cover


# --------------------------------------------------------------------------- #
# Optional single-model speech-to-speech
# --------------------------------------------------------------------------- #
class SpeechToSpeechAdapter(ProviderAdapter):
    """Single-model audio-in/audio-out path (e.g. OpenAI Realtime).

    Lower latency than the STT->LLM->TTS chain, but yields no intermediate transcript
    to audit. Offered as an alternative pipeline mode per agent.
    """

    layer = "s2s"

    @abc.abstractmethod
    async def converse(
        self, audio: AsyncIterator[AudioChunk]
    ) -> AsyncIterator[AudioChunk]:
        raise NotImplementedError
        yield  # pragma: no cover
