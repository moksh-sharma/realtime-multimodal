from __future__ import annotations

from dataclasses import dataclass

from rtvoice.models import DegradationLevel
from rtvoice.timeouts import StageTimeoutError


@dataclass(frozen=True)
class DegradationDecision:
    level: DegradationLevel
    reason: str
    user_message: str


# Simple intent → cached reply for offline / overload
_RESPONSE_CACHE: dict[str, str] = {
    "hello": "Hello! I'm running in degraded mode but still here. Ask me anything.",
    "time": "I can't reach the clock service right now. Check your system clock.",
    "help": "Say a short question. I'll answer in text if voice synthesis is slow.",
    "default": "I'm having trouble with the full voice pipeline. Here's a text response instead.",
}


class DegradationPolicy:
    """
    Ladder: FULL → TEXT_LLM (skip TTS) → CACHED → MINIMAL.
    Triggered by budget overruns, timeouts, or backend errors.
    """

    def __init__(self, *, cache_enabled: bool = True) -> None:
        self.cache_enabled = cache_enabled
        self._level = DegradationLevel.FULL

    @property
    def level(self) -> DegradationLevel:
        return self._level

    def on_budget_warn(self, stage: str, overrun_ms: float) -> DegradationDecision | None:
        """Soft signal: pre-emptively skip expensive work."""
        if stage == "tts_first_chunk" and overrun_ms > 0:
            return self._downgrade(DegradationLevel.TEXT_LLM, f"TTS budget overrun ({overrun_ms:.0f}ms)")
        if stage == "llm_ttft" and overrun_ms > 100:
            return self._downgrade(DegradationLevel.CACHED, f"LLM slow TTFT (+{overrun_ms:.0f}ms)")
        return None

    def on_timeout(self, err: StageTimeoutError, transcript: str) -> DegradationDecision:
        if err.stage in ("stt_final", "stt_partial"):
            return self._downgrade(
                DegradationLevel.MINIMAL,
                f"STT timeout ({err.timeout_ms}ms)",
                user_message="I didn't catch that in time. Please try again, a bit shorter.",
            )
        if err.stage in ("llm_ttft", "llm_total"):
            if self.cache_enabled:
                cached = self._cached_reply(transcript)
                return self._downgrade(
                    DegradationLevel.CACHED,
                    f"LLM timeout ({err.stage})",
                    user_message=cached,
                )
            return self._downgrade(
                DegradationLevel.MINIMAL,
                f"LLM timeout ({err.stage})",
            )
        if err.stage.startswith("tts"):
            return self._downgrade(
                DegradationLevel.TEXT_LLM,
                f"TTS timeout ({err.timeout_ms}ms)",
            )
        return self._downgrade(DegradationLevel.MINIMAL, f"Timeout in {err.stage}")

    def on_e2e_exceeded(self) -> DegradationDecision:
        return self._downgrade(
            DegradationLevel.TEXT_LLM,
            "End-to-end budget exceeded",
            user_message=_RESPONSE_CACHE["default"],
        )

    def on_backend_error(self, stage: str, error: str) -> DegradationDecision:
        if stage == "llm" and self.cache_enabled:
            return self._downgrade(DegradationLevel.CACHED, error)
        return self._downgrade(DegradationLevel.MINIMAL, f"{stage} error: {error}")

    def _cached_reply(self, transcript: str) -> str:
        lower = transcript.lower()
        for key, reply in _RESPONSE_CACHE.items():
            if key != "default" and key in lower:
                return reply
        return _RESPONSE_CACHE["default"]

    def _downgrade(
        self,
        level: DegradationLevel,
        reason: str,
        user_message: str | None = None,
    ) -> DegradationDecision:
        # Only move down the ladder, never up mid-turn
        order = [DegradationLevel.FULL, DegradationLevel.TEXT_LLM, DegradationLevel.CACHED, DegradationLevel.MINIMAL]
        if order.index(level) > order.index(self._level):
            self._level = level
        msg = user_message or _RESPONSE_CACHE.get("default", "Service unavailable.")
        return DegradationDecision(level=self._level, reason=reason, user_message=msg)
