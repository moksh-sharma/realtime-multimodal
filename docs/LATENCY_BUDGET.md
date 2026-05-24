# Latency Budget — Real-Time Voice Assistant

This document decomposes **end-to-end (E2E)** latency from *user stops speaking* to *first byte of assistant audio*. Budgets are enforced in code (`config.py`, `pipeline.py`) and reported per turn.

## Target SLA

| Metric | Target | Hard timeout |
|--------|--------|--------------|
| E2E (stop-speaking → first audio) | **≤ 2500 ms** | 4000 ms |
| Time to first token (LLM) | ≤ 450 ms | 2200 ms (full LLM) |
| Time to first partial (STT) | ≤ 350 ms | 900 ms (STT) |

## Stage breakdown (default budgets)

```
User stops speaking
        │
        ▼
┌───────────────────┐
│ capture_buffer    │  80 ms   Ring buffer (20 ms frames × N)
└─────────┬─────────┘
          ▼
┌───────────────────┐
│ vad_detect        │ 120 ms   End-of-utterance (overlaps capture tail)
└─────────┬─────────┘
          ▼
┌───────────────────┐
│ network_ingress   │  40 ms   WebSocket / edge RTT
└─────────┬─────────┘
          ▼
┌───────────────────┐
│ stt_partial       │ 350 ms   First partial (UI / barge-in hints)
└─────────┬─────────┘
          ▼
┌───────────────────┐
│ stt_final         │ 550 ms   Gates LLM — on critical path
└─────────┬─────────┘
          ▼
┌───────────────────┐
│ intent            │  80 ms   Route, safety, tool selection
└─────────┬─────────┘
          ▼
┌───────────────────┐
│ llm_ttft          │ 450 ms   Perceived “thinking” — stream tokens early
└─────────┬─────────┘
          ▼
┌───────────────────┐
│ llm_total         │1800 ms   Enough text to start TTS (may truncate)
└─────────┬─────────┘
          ▼
┌───────────────────┐
│ tts_first_chunk   │ 200 ms   First playable PCM
└─────────┬─────────┘
          ▼
┌───────────────────┐
│ playback_buffer   │  60 ms   Jitter buffer before speaker
└─────────┬─────────┘
          ▼
    Speaker output
```

**Critical path sum (sequential):** ~3730 ms theoretical — in practice stages overlap (VAD during capture; TTS starts before LLM finishes). The **E2E SLA of 2500 ms** assumes:

- Streaming STT partials do not block the critical path.
- LLM streams tokens; TTS begins after ~1 sentence, not full completion.
- Parallelism saves ~800–1200 ms vs naive sequential sum.

## What “real-time” means here

1. **Deadlines, not averages** — Each stage has a budget; overruns emit `budget_warn` and may trigger degradation.
2. **Streaming** — Partial STT, LLM tokens, and TTS chunks reduce *perceived* latency (TTFT).
3. **Cancellation** — `asyncio.wait_for` hard-stops slow backends (`timeouts.py`).
4. **Graceful degradation** — FULL → TEXT_LLM → CACHED → MINIMAL (`degradation.py`).
5. **Observable** — Every turn exports spans (duration, budget, overrun) as JSON.

## Degradation ladder

| Level | Trigger examples | User experience |
|-------|------------------|-----------------|
| FULL | All within budget | Voice in, voice out |
| TEXT_LLM | TTS slow / E2E exceeded | Text reply, no audio |
| CACHED | LLM timeout | Short canned answer by intent |
| MINIMAL | STT timeout | “Didn’t catch that — try again” |

## Tuning

Copy `.env.example` → `.env` and adjust budgets. Run:

```bash
rtvoice --budget
rtvoice-sim -n 50
```

Compare p50/p95 E2E against your SLA.
