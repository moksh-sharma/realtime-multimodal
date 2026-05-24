from __future__ import annotations

from rtvoice.config import Settings
from rtvoice.metrics import LatencyTracker
from rtvoice.models import PipelineEventType


def check_budget(tracker: LatencyTracker, stage: str) -> dict | None:
    """Return budget_warn event payload if stage overran its budget."""
    for span in tracker._spans:  # noqa: SLF001 — intentional inspection
        if span.name == stage and span.end_ms is not None and span.overrun_ms > 0:
            return {
                "type": PipelineEventType.BUDGET_WARN.value,
                "stage": stage,
                "overrun_ms": round(span.overrun_ms, 2),
                "duration_ms": round(span.duration_ms, 2),
                "budget_ms": span.budget_ms,
            }
    return None


def compute_budget_table(settings: Settings) -> list[dict]:
    """
    Static decomposition for docs / CLI.
    Parallel work (e.g. VAD during capture) shown with overlap note.
    """
    b = settings.stage_budgets
    rows = [
        ("capture_buffer", b["capture_buffer"], "Ring buffer fills; 20ms frames × N", False),
        ("vad_detect", b["vad_detect"], "End-of-utterance; overlaps last 100ms of capture", True),
        ("network_ingress", b["network_ingress"], "Client → edge WebSocket / UDP", False),
        ("stt_partial", b["stt_partial"], "First partial transcript (UX feedback)", False),
        ("stt_final", b["stt_final"], "Final transcript gates LLM", False),
        ("intent", b["intent"], "Routing / safety / tool pick", False),
        ("llm_ttft", b["llm_ttft"], "Time to first token (perceived intelligence)", False),
        ("llm_total", b["llm_total"], "Full generation or until enough for TTS", False),
        ("tts_first_chunk", b["tts_first_chunk"], "Time to first playable audio", False),
        ("playback_buffer", b["playback_buffer"], "Jitter buffer before speaker", False),
    ]
    critical_sum = sum(r[1] for r in rows if not r[3])
    return [
        {
            "stage": name,
            "budget_ms": ms,
            "notes": notes,
            "parallel": parallel,
        }
        for name, ms, notes, parallel in rows
    ] + [
        {
            "stage": "_critical_path_sum",
            "budget_ms": critical_sum,
            "notes": "Sequential sum; E2E target ≤ settings.e2e_budget_ms",
            "parallel": False,
        },
        {
            "stage": "e2e_sla",
            "budget_ms": settings.e2e_budget_ms,
            "notes": "User stop-speaking → first audio byte out",
            "parallel": False,
        },
    ]
