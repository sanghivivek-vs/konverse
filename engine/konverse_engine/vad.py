"""Voice-activity detection and end-of-turn detection.

End-of-turn detection drives perceived responsiveness more than anything else: we
must react when the caller has actually *finished* speaking, not merely paused. This
module provides a lightweight, provider-agnostic detector the pipeline can use when the
STT provider does not supply its own end-of-turn signal (Deepgram Flux, AssemblyAI,
etc. do — in that case the pipeline trusts the adapter's `end_of_turn_confidence`).

The detector combines an energy-based VAD with a silence timer: speech is "ended" once
trailing silence exceeds `end_of_turn_silence_ms` after speech was seen.
"""

from __future__ import annotations

import audioop
from dataclasses import dataclass

from .instrumentation import now_ms
from .providers.base import AudioChunk


@dataclass
class TurnState:
    speaking: bool = False
    speech_seen: bool = False
    last_voice_ms: float | None = None


class EndOfTurnDetector:
    """Energy + silence-timer end-of-turn detector.

    Feed it inbound audio chunks; it returns True on the chunk that completes a turn
    (caller spoke, then stayed silent past the threshold).
    """

    def __init__(
        self,
        silence_ms: int = 700,
        energy_threshold: int = 500,
        min_speech_ms: int = 200,
    ) -> None:
        self.silence_ms = silence_ms
        self.energy_threshold = energy_threshold
        self.min_speech_ms = min_speech_ms
        self._state = TurnState()
        self._speech_started_ms: float | None = None

    def reset(self) -> None:
        self._state = TurnState()
        self._speech_started_ms = None

    @property
    def speaking(self) -> bool:
        return self._state.speaking

    def _rms(self, chunk: AudioChunk) -> int:
        """RMS amplitude of a chunk, normalised from mulaw if needed."""
        data = chunk.data
        if chunk.encoding == "mulaw":
            data = audioop.ulaw2lin(data, 2)
        try:
            return audioop.rms(data, 2)
        except audioop.error:
            return 0

    def push(self, chunk: AudioChunk) -> bool:
        """Process one chunk. Returns True when the caller's turn has ended."""
        ts = now_ms()
        is_voice = self._rms(chunk) >= self.energy_threshold

        if is_voice:
            if not self._state.speaking:
                self._speech_started_ms = ts
            self._state.speaking = True
            self._state.speech_seen = True
            self._state.last_voice_ms = ts
            return False

        # silence
        if not self._state.speech_seen or self._state.last_voice_ms is None:
            return False

        spoke_long_enough = (
            self._speech_started_ms is not None
            and (self._state.last_voice_ms - self._speech_started_ms) >= self.min_speech_ms
        )
        silent_long_enough = (ts - self._state.last_voice_ms) >= self.silence_ms

        if self._state.speaking and spoke_long_enough and silent_long_enough:
            self._state.speaking = False
            return True
        return False
