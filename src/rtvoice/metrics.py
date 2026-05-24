from __future__ import annotations

import time
from contextlib import asynccontextmanager
from typing import AsyncIterator

from rtvoice.models import DegradationLevel, LatencyReport, StageSpan


def now_ms() -> float:
    return time.perf_counter() * 1000.0


class LatencyTracker:
    """Per-session wall-clock spans aligned to configured budgets."""

    def __init__(self, session_id: str, budgets: dict[str, int], e2e_budget_ms: int) -> None:
        self.session_id = session_id
        self.budgets = budgets
        self.e2e_budget_ms = e2e_budget_ms
        self._origin_ms = now_ms()
        self._spans: list[StageSpan] = []
        self._open: dict[str, StageSpan] = {}

    def elapsed_since_origin(self) -> float:
        return now_ms() - self._origin_ms

    def start(self, stage: str, **metadata: object) -> None:
        self._open[stage] = StageSpan(
            name=stage,
            start_ms=now_ms(),
            budget_ms=self.budgets.get(stage, 0),
            metadata={k: v for k, v in metadata.items() if v is not None},
        )

    def end(self, stage: str, **metadata: object) -> StageSpan:
        span = self._open.pop(stage)
        span.end_ms = now_ms()
        span.metadata.update({k: v for k, v in metadata.items() if v is not None})
        self._spans.append(span)
        return span

    def critical_path_ms(self) -> float:
        """Sum of sequential stages on the voice→response critical path."""
        sequential = [
            "capture_buffer",
            "vad_detect",
            "network_ingress",
            "stt_final",
            "intent",
            "llm_ttft",
            "llm_total",
            "tts_first_chunk",
            "playback_buffer",
        ]
        total = 0.0
        by_name = {s.name: s for s in self._spans}
        for name in sequential:
            span = by_name.get(name)
            if span and span.end_ms is not None:
                total += span.duration_ms
        return total

    def build_report(
        self,
        degradation: DegradationLevel,
        ttft_ms: float | None = None,
    ) -> LatencyReport:
        e2e = self.elapsed_since_origin()
        return LatencyReport(
            session_id=self.session_id,
            spans=list(self._spans),
            degradation=degradation,
            e2e_ms=e2e,
            e2e_budget_ms=self.e2e_budget_ms,
            ttft_ms=ttft_ms,
            critical_path_ms=self.critical_path_ms(),
        )


@asynccontextmanager
async def track_stage(tracker: LatencyTracker, stage: str, **meta: object) -> AsyncIterator[None]:
    tracker.start(stage, **meta)
    try:
        yield
    finally:
        tracker.end(stage)


def percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    if len(values) == 1:
        return values[0]
    sorted_vals = sorted(values)
    rank = (p / 100.0) * (len(sorted_vals) - 1)
    low = int(rank)
    high = min(low + 1, len(sorted_vals) - 1)
    weight = rank - low
    return sorted_vals[low] * (1 - weight) + sorted_vals[high] * weight
