"""Agent configuration schema.

An agent is defined entirely by a JSON config — prompt, welcome message, languages,
the provider + model chosen for each layer (STT/LLM/TTS/telephony), voice, call
settings, tools, and knowledge-base references. The engine consumes this config and
nothing else; the control plane (API) produces it. This mirrors Bolna's
config-as-JSON pattern so agents are portable and diffable.

These Pydantic models are the single source of truth for the config shape and are
shared by the engine (to run an agent) and the API (to validate what the dashboard
saves).
"""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class Layer(str, Enum):
    TELEPHONY = "telephony"
    STT = "stt"
    LLM = "llm"
    TTS = "tts"
    S2S = "s2s"  # optional single-model speech-to-speech path


class ProviderSelection(BaseModel):
    """Primary provider plus an ordered fallback chain for a single layer.

    The engine routes to `provider`/`model`; on latency-SLA breach, error, or timeout
    it fails over down `fallbacks` in order. `traffic_split` optionally diverts a
    fraction of calls to an alternate provider for A/B evaluation.
    """

    provider: str = Field(..., description="Registered provider name, e.g. 'deepgram'.")
    model: str | None = Field(None, description="Model/voice id within the provider.")
    fallbacks: list["ProviderSelection"] = Field(default_factory=list)
    traffic_split: dict[str, float] = Field(
        default_factory=dict,
        description="Optional A/B split, provider_name -> fraction (sums to <= 1).",
    )
    # Free-form, provider-specific knobs (e.g. STT keyterms, TTS speed, LLM temperature).
    options: dict[str, Any] = Field(default_factory=dict)


class LLMConfig(ProviderSelection):
    temperature: float = 0.7
    max_tokens: int = 512
    # When set, the engine offers cheap "flash" models for cost-sensitive turns.
    fast_model: str | None = None


class CallSettings(BaseModel):
    """Call-level behaviour knobs."""

    max_duration_seconds: int = 600
    # Don't transcribe / react to anything the caller says before the welcome plays.
    ignore_speech_before_welcome: bool = True
    welcome_message_delay_ms: int = 0
    # End-of-turn: silence after speech that counts as the caller having stopped.
    end_of_turn_silence_ms: int = 700
    # Barge-in: let the caller interrupt the agent mid-utterance.
    allow_barge_in: bool = True
    # Filler audio while waiting on a slow tool/LLM ("let me check that").
    filler_audio_enabled: bool = True
    record_call: bool = True
    # Region routing hint for the telephony layer, e.g. "in" for India routing.
    region: str | None = None


class ToolDefinition(BaseModel):
    """A function the agent can call mid-conversation.

    The result is fed back into the LLM context for the next utterance (book
    appointment, look up order, send SMS/email, hit CRM/calendar, ...).
    """

    name: str
    description: str
    parameters: dict[str, Any] = Field(
        default_factory=dict, description="JSON Schema for the tool's arguments."
    )
    # How the engine invokes it. 'http' is the default; others added as adapters land.
    kind: str = "http"
    endpoint: str | None = None
    headers: dict[str, str] = Field(default_factory=dict)
    timeout_ms: int = 8000


class KnowledgeBaseRef(BaseModel):
    """Reference to a per-agent RAG index in the control plane."""

    kb_id: str
    top_k: int = 4


class AgentConfig(BaseModel):
    """The complete definition of a voice agent."""

    agent_id: str
    name: str

    # Conversation
    system_prompt: str
    welcome_message: str | None = None
    # Primary first; additional languages enable multi-language handling.
    languages: list[str] = Field(default_factory=lambda: ["en"])

    # Provider selections per layer
    telephony: ProviderSelection
    stt: ProviderSelection
    llm: LLMConfig
    tts: ProviderSelection
    # If set, run the single-model speech-to-speech path instead of STT->LLM->TTS.
    speech_to_speech: ProviderSelection | None = None

    call: CallSettings = Field(default_factory=CallSettings)
    tools: list[ToolDefinition] = Field(default_factory=list)
    knowledge_bases: list[KnowledgeBaseRef] = Field(default_factory=list)

    # Tenancy / billing context the engine needs to meter the call.
    tenant_id: str | None = None
    sub_account_id: str | None = None

    def uses_s2s(self) -> bool:
        return self.speech_to_speech is not None


ProviderSelection.model_rebuild()
