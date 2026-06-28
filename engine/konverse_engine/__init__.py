"""Konverse orchestration engine — the real-time hot path.

Wires Speech-to-Text -> LLM -> Text-to-Speech together over websockets and drives
live phone calls under a 700 ms voice-to-voice latency budget. Providers on every
layer are pluggable behind common interfaces (see `providers.base`) with primary +
fallback chains (see `registry`).
"""

__version__ = "0.0.1"
