"""In-memory mock adapters.

These let the full pipeline run end-to-end — and be tested — without any vendor keys
or network. They register under the name ``mock`` on every layer, so an agent config
that selects ``mock`` everywhere exercises the real orchestration loop (streaming,
barge-in, tool calls, instrumentation) deterministically. Real adapters (Twilio,
Deepgram, OpenAI/Anthropic, Cartesia, ...) land beside these in Phase 1.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from decimal import Decimal
from typing import Any

from ..registry import register
from .base import (
    AudioChunk,
    LLMAdapter,
    LLMDelta,
    STTAdapter,
    TelephonyAdapter,
    Transcript,
    TTSAdapter,
    Usage,
)


@register("telephony", "mock")
class MockTelephony(TelephonyAdapter):
    name = "mock"

    def __init__(self, model: str | None = None, scripted_audio: list[bytes] | None = None, **opts: Any):
        super().__init__(model, **opts)
        self._inbound = scripted_audio or [b"\x00" * 160, b"\x00" * 160]
        self.played: list[AudioChunk] = []
        self._stopped = False

    async def media_in(self) -> AsyncIterator[AudioChunk]:
        for frame in self._inbound:
            await asyncio.sleep(0)
            yield AudioChunk(data=frame)

    async def media_out(self, chunk: AudioChunk) -> None:
        self.played.append(chunk)

    async def stop_playback(self) -> None:
        self._stopped = True

    def estimate_cost(self, usage: Usage) -> Decimal:
        return Decimal("0.0085") * Decimal(usage.seconds) / Decimal(60)


@register("stt", "mock")
class MockSTT(STTAdapter):
    name = "mock"

    def __init__(self, model: str | None = None, scripted_text: list[str] | None = None, **opts: Any):
        super().__init__(model, **opts)
        self._texts = scripted_text or ["hello", "what are your hours"]

    async def transcribe(self, audio: AsyncIterator[AudioChunk]) -> AsyncIterator[Transcript]:
        # Drain a little audio, then emit a scripted final transcript per utterance.
        idx = 0
        async for _ in audio:
            if idx < len(self._texts):
                yield Transcript(text=self._texts[idx], is_final=True, end_of_turn_confidence=0.9)
                idx += 1
            else:
                return

    def estimate_cost(self, usage: Usage) -> Decimal:
        return Decimal("0.0043") * Decimal(usage.seconds) / Decimal(60)


@register("llm", "mock")
class MockLLM(LLMAdapter):
    name = "mock"

    async def complete(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None, **kw: Any
    ) -> AsyncIterator[LLMDelta]:
        last = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
        for tok in f"You said: {last}. How can I help?".split():
            await asyncio.sleep(0)
            yield LLMDelta(text=tok + " ")
        yield LLMDelta(is_final=True)

    def estimate_cost(self, usage: Usage) -> Decimal:
        return Decimal("0.0000005") * Decimal(usage.input_tokens + usage.output_tokens)


@register("tts", "mock")
class MockTTS(TTSAdapter):
    name = "mock"

    async def synthesize(self, text: AsyncIterator[str] | str) -> AsyncIterator[AudioChunk]:
        content = text if isinstance(text, str) else "".join([t async for t in text])
        # One chunk per ~10 chars to mimic streamed audio.
        for i in range(0, max(len(content), 1), 10):
            await asyncio.sleep(0)
            yield AudioChunk(data=b"\x00" * 160)

    def estimate_cost(self, usage: Usage) -> Decimal:
        return Decimal("0.00003") * Decimal(usage.characters)
