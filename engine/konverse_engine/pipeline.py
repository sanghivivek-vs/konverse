"""The orchestration pipeline — one instance drives one live call.

This is the hot path. Per turn it overlaps streaming STT -> LLM -> TTS, handles
barge-in (caller speaks while the agent talks -> stop TTS, cancel LLM, re-listen),
executes tool calls mid-conversation, and records `TurnMetrics` for billing + QA.

It talks only to `FallbackChain`-wrapped adapters, so providers are swappable and
fail over transparently. Concrete adapters are not required here — the pipeline is
written against the interfaces in `providers.base`.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any

from .config import AgentConfig
from .instrumentation import LatencyAggregator, StageTimer, TurnMetrics, now_ms
from .providers.base import (
    AudioChunk,
    LLMAdapter,
    STTAdapter,
    TelephonyAdapter,
    ToolCall,
    Transcript,
    TTSAdapter,
)
from .registry import FallbackChain, build_chain

log = logging.getLogger("konverse.pipeline")

ToolExecutor = Callable[[ToolCall], Awaitable[dict[str, Any]]]
MetricsSink = Callable[[TurnMetrics], None]


class CallPipeline:
    """Owns the lifecycle and per-turn loop of a single call."""

    def __init__(
        self,
        config: AgentConfig,
        *,
        tool_executor: ToolExecutor | None = None,
        metrics_sink: MetricsSink | None = None,
        **adapter_ctx: Any,
    ) -> None:
        self.config = config
        self.call_id = adapter_ctx.get("call_id", config.agent_id)
        self._tool_executor = tool_executor
        self._metrics_sink = metrics_sink
        self._adapter_ctx = adapter_ctx

        self.latency = LatencyAggregator()
        self.history: list[dict[str, Any]] = [
            {"role": "system", "content": config.system_prompt}
        ]
        self._turn_index = 0
        self._stop = asyncio.Event()
        self._tts_task: asyncio.Task | None = None

        # Build fallback chains per layer. Switches are recorded onto the current turn.
        self._switches: list[str] = []
        self.telephony: FallbackChain = build_chain(
            "telephony", config.telephony, on_switch=self._note_switch, **adapter_ctx
        )
        self.stt: FallbackChain = build_chain(
            "stt", config.stt, on_switch=self._note_switch, **adapter_ctx
        )
        self.llm: FallbackChain = build_chain(
            "llm", config.llm, on_switch=self._note_switch, **adapter_ctx
        )
        self.tts: FallbackChain = build_chain(
            "tts", config.tts, on_switch=self._note_switch, **adapter_ctx
        )

    # ----------------------------------------------------------------- events
    def _note_switch(self, frm: str, to: str, err: Exception | None) -> None:
        self._switches.append(f"{frm}->{to}")

    # ----------------------------------------------------------------- run
    async def run(self) -> None:
        """Drive the call: play the welcome, then loop turns until teardown."""
        tel: TelephonyAdapter = self.telephony.active  # type: ignore[assignment]
        try:
            if self.config.welcome_message and self.config.call.welcome_message_delay_ms:
                await asyncio.sleep(self.config.call.welcome_message_delay_ms / 1000)
            if self.config.welcome_message:
                await self._speak(self.config.welcome_message)

            async for transcript in self._listen():
                if self._stop.is_set():
                    break
                if not transcript.is_final or not transcript.text.strip():
                    continue
                await self._handle_turn(transcript)
        finally:
            await self.aclose()

    async def aclose(self) -> None:
        self._stop.set()
        await self._cancel_tts()
        for chain in (self.telephony, self.stt, self.llm, self.tts):
            await chain.aclose()

    # ----------------------------------------------------------------- listen
    async def _listen(self) -> AsyncIterator[Transcript]:
        """Stream inbound audio through STT, surfacing barge-in to any active TTS."""
        tel: TelephonyAdapter = self.telephony.active  # type: ignore[assignment]
        stt: STTAdapter = self.stt.active  # type: ignore[assignment]

        async def tapped_audio() -> AsyncIterator[AudioChunk]:
            async for chunk in tel.media_in():
                if self._stop.is_set():
                    return
                # Barge-in: caller audio arriving while we're speaking cuts playback.
                if self.config.call.allow_barge_in and self._tts_task and not self._tts_task.done():
                    await self._cancel_tts()
                    await tel.stop_playback()
                yield chunk

        async for t in stt.transcribe(tapped_audio()):
            yield t

    # ----------------------------------------------------------------- turn
    async def _handle_turn(self, transcript: Transcript) -> None:
        """One full turn: STT (done) -> LLM (stream) -> TTS (stream), instrumented."""
        self._turn_index += 1
        self._switches = []
        metrics = TurnMetrics(call_id=self.call_id, turn_index=self._turn_index)
        turn_start = now_ms()

        self.history.append({"role": "user", "content": transcript.text})

        llm_timer = StageTimer()
        llm: LLMAdapter = self.llm.active  # type: ignore[assignment]
        tools = [self._tool_schema(t) for t in self.config.tools] or None

        spoken: list[str] = []
        pending_tool: ToolCall | None = None
        async for delta in llm.complete(self.history, tools=tools):
            if delta.text:
                llm_timer.mark()
                spoken.append(delta.text)
            if delta.tool_call is not None:
                pending_tool = delta.tool_call
        llm_timer.end()
        metrics.llm_ttft_ms = llm_timer.ttfb_ms

        # Tool call mid-turn: execute, feed the result back, continue the utterance.
        if pending_tool is not None:
            result = await self._run_tool(pending_tool)
            self.history.append(
                {"role": "tool", "tool_call_id": pending_tool.id, "content": str(result)}
            )
            async for delta in llm.complete(self.history, tools=tools):
                if delta.text:
                    spoken.append(delta.text)

        text = "".join(spoken).strip()
        if text:
            self.history.append({"role": "assistant", "content": text})
            tts_ttfa = await self._speak(text)
            metrics.tts_ttfa_ms = tts_ttfa

        metrics.total_turn_ms = now_ms() - turn_start
        metrics.provider_switches = list(self._switches)
        self.latency.add(metrics)
        if self._metrics_sink:
            self._metrics_sink(metrics)
        if not metrics.within_budget():
            log.info("Turn %d over budget: %.0fms", self._turn_index, metrics.total_turn_ms or 0)

    # ----------------------------------------------------------------- speak
    async def _speak(self, text: str) -> float | None:
        """Stream TTS audio to the caller. Returns time-to-first-audio in ms."""
        tts: TTSAdapter = self.tts.active  # type: ignore[assignment]
        tel: TelephonyAdapter = self.telephony.active  # type: ignore[assignment]
        timer = StageTimer()

        async def _play() -> None:
            async for chunk in tts.synthesize(text):
                timer.mark()
                if self._stop.is_set():
                    return
                await tel.media_out(chunk)

        self._tts_task = asyncio.create_task(_play())
        try:
            await self._tts_task
        except asyncio.CancelledError:  # barge-in cancelled playback
            pass
        return timer.ttfb_ms

    async def _cancel_tts(self) -> None:
        if self._tts_task and not self._tts_task.done():
            self._tts_task.cancel()
            try:
                await self._tts_task
            except asyncio.CancelledError:
                pass
        self._tts_task = None

    # ----------------------------------------------------------------- tools
    def _tool_schema(self, tool: Any) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description,
                "parameters": tool.parameters,
            },
        }

    async def _run_tool(self, call: ToolCall) -> dict[str, Any]:
        if self._tool_executor is None:
            return {"error": "no tool executor configured"}
        try:
            return await self._tool_executor(call)
        except Exception as exc:  # tool failures must not kill the call
            log.exception("Tool %s failed", call.name)
            return {"error": str(exc)}
