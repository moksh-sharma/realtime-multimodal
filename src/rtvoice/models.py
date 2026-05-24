from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class DegradationLevel(str, Enum):
    FULL = "full"  # voice in, streaming LLM, voice out
    TEXT_LLM = "text_llm"  # skip TTS, return text
    CACHED = "cached"  # template / cache hit
    MINIMAL = "minimal"  # static apology + retry hint


class PipelineEventType(str, Enum):
    STT_PARTIAL = "stt_partial"
    STT_FINAL = "stt_final"
    LLM_TOKEN = "llm_token"
    LLM_DONE = "llm_done"
    TTS_CHUNK = "tts_chunk"
    DEGRADED = "degraded"
    BUDGET_WARN = "budget_warn"
    TIMEOUT = "timeout"
    DONE = "done"
    ERROR = "error"


@dataclass
class StageSpan:
    name: str
    start_ms: float
    end_ms: float | None = None
    budget_ms: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def duration_ms(self) -> float:
        if self.end_ms is None:
            return 0.0
        return self.end_ms - self.start_ms

    @property
    def overrun_ms(self) -> float:
        if not self.budget_ms:
            return 0.0
        return max(0.0, self.duration_ms - self.budget_ms)

    @property
    def within_budget(self) -> bool:
        return self.overrun_ms <= 0


@dataclass
class LatencyReport:
    session_id: str
    spans: list[StageSpan] = field(default_factory=list)
    degradation: DegradationLevel = DegradationLevel.FULL
    e2e_ms: float = 0.0
    e2e_budget_ms: int = 2500
    ttft_ms: float | None = None  # time to first token (LLM or TTS)
    critical_path_ms: float = 0.0

    def add_span(self, span: StageSpan) -> None:
        self.spans.append(span)

    def to_dict(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "e2e_ms": round(self.e2e_ms, 2),
            "e2e_budget_ms": self.e2e_budget_ms,
            "e2e_within_budget": self.e2e_ms <= self.e2e_budget_ms,
            "ttft_ms": round(self.ttft_ms, 2) if self.ttft_ms is not None else None,
            "critical_path_ms": round(self.critical_path_ms, 2),
            "degradation": self.degradation.value,
            "stages": [
                {
                    "name": s.name,
                    "duration_ms": round(s.duration_ms, 2),
                    "budget_ms": s.budget_ms,
                    "overrun_ms": round(s.overrun_ms, 2),
                    "within_budget": s.within_budget,
                    **s.metadata,
                }
                for s in self.spans
            ],
        }


@dataclass
class PipelineResult:
    transcript: str
    response_text: str
    audio_chunks: list[bytes]
    report: LatencyReport
    events: list[dict[str, Any]] = field(default_factory=list)
