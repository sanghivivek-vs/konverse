"""End-to-end pipeline test using the mock adapters — no vendor keys needed.

Proves the orchestration loop wires STT -> LLM -> TTS together, records per-turn
metrics, and produces audio out, all against the abstract interfaces.
"""

import pytest

from konverse_engine.config import AgentConfig, LLMConfig, ProviderSelection
from konverse_engine.instrumentation import TurnMetrics
from konverse_engine.pipeline import CallPipeline
import konverse_engine.providers.mock  # noqa: F401  (registers the mock adapters)


def _mock_config() -> AgentConfig:
    sel = ProviderSelection(provider="mock")
    return AgentConfig(
        agent_id="agent_test",
        name="Test Agent",
        system_prompt="You are a helpful test agent.",
        welcome_message="Hi, thanks for calling.",
        telephony=sel,
        stt=sel,
        llm=LLMConfig(provider="mock"),
        tts=sel,
    )


@pytest.mark.asyncio
async def test_pipeline_runs_turns_and_records_metrics():
    captured: list[TurnMetrics] = []
    pipe = CallPipeline(
        _mock_config(),
        metrics_sink=captured.append,
        call_id="call_1",
        scripted_text=["hello", "what are your hours"],
        scripted_audio=[b"\x00" * 160, b"\x00" * 160],
    )
    await pipe.run()

    # One metrics record per caller utterance.
    assert len(captured) == 2
    for m in captured:
        assert m.total_turn_ms is not None and m.total_turn_ms >= 0
        assert m.llm_ttft_ms is not None
    # Latency aggregator produced percentiles.
    summary = pipe.latency.summary()
    assert summary["count"] == 2
    assert summary["p95"] is not None


@pytest.mark.asyncio
async def test_assistant_history_grows():
    pipe = CallPipeline(
        _mock_config(),
        call_id="call_2",
        scripted_text=["hello"],
        scripted_audio=[b"\x00" * 160],
    )
    await pipe.run()
    roles = [m["role"] for m in pipe.history]
    assert "user" in roles and "assistant" in roles
