# Project 5: Real-Time Multimodal Application

A **streaming voice assistant pipeline** with an explicit **end-to-end latency budget**, **per-stage timeouts**, and **graceful degradation** when backends slip. Built to show how real-time multimodal systems are engineered—not just wired together.

```
┌─────────────┐    ┌──────────────┐    ┌─────────┐    ┌─────────┐    ┌─────────┐
│  Capture +  │───▶│  STT stream  │───▶│   LLM   │───▶│   TTS   │───▶│ Playback│
│  VAD        │    │  partial→final│    │  stream │    │  stream │    │ buffer  │
└─────────────┘    └──────────────┘    └─────────┘    └─────────┘    └─────────┘
       │                  │                  │              │
       └──────────────────┴──────────────────┴──────────────┘
                    LatencyTracker + budgets + degradation ladder
```

## Quick start

```bash
cd realtime-multimodal
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

# Print the latency budget table
rtvoice --budget

# Run one simulated voice turn (no mic / cloud required)
rtvoice

# Monte-carlo E2E percentiles
rtvoice-sim -n 20

# Web UI + WebSocket streaming
rtvoice-server
# open http://127.0.0.1:8765
```

### With Ollama (real LLM, mock STT/TTS)

```bash
cp .env.example .env
# MOCK_BACKENDS=false
export MOCK_BACKENDS=false
ollama pull llama3.2:1b
rtvoice
```

## Commands

| Command | Purpose |
|---------|---------|
| `rtvoice --budget` | Show per-stage latency budgets |
| `rtvoice` | Run one turn, print stage timings |
| `rtvoice --json data/session.json` | Export full trace |
| `rtvoice-sim -n N` | N turns → E2E p50/p95 |
| `rtvoice-server` | FastAPI + WebSocket demo UI |

## Latency budget (summary)

| Stage | Budget | Role |
|-------|--------|------|
| capture_buffer | 80 ms | Frame ring buffer |
| vad_detect | 120 ms | End-of-utterance |
| network_ingress | 40 ms | Client → server |
| stt_partial | 350 ms | Early transcript (UX) |
| stt_final | 550 ms | Gates LLM |
| intent | 80 ms | Routing / safety |
| llm_ttft | 450 ms | Time to first token |
| llm_total | 1800 ms | Generation cap |
| tts_first_chunk | 200 ms | Time to first audio |
| playback_buffer | 60 ms | Jitter buffer |
| **E2E SLA** | **2500 ms** | Stop-speaking → first audio |

Full analysis: [docs/LATENCY_BUDGET.md](docs/LATENCY_BUDGET.md)

## Graceful degradation

When a stage overruns its budget or hits a **hard timeout**, the pipeline steps down:

1. **FULL** — voice → LLM stream → TTS stream  
2. **TEXT_LLM** — skip TTS, return text  
3. **CACHED** — intent-matched template (LLM timeout)  
4. **MINIMAL** — apology + retry (STT timeout)

Implemented in `src/rtvoice/degradation.py` and triggered from `pipeline.py`.

## Real-time systems concepts demonstrated

- **Deadline-oriented design** — budgets per stage, not “hope it’s fast”
- **Streaming critical path** — partial STT / token / audio chunks cut perceived latency
- **Timeouts with cancellation** — `asyncio.wait_for` on stages and E2E
- **Degradation ladder** — reduce work under pressure instead of hanging
- **Observability** — every turn emits spans, overruns, and TTFT

## Project layout

```
realtime-multimodal/
├── docs/LATENCY_BUDGET.md
├── src/rtvoice/
│   ├── pipeline.py      # Orchestrator
│   ├── budget.py        # Budget table + overrun checks
│   ├── degradation.py   # Graceful degradation
│   ├── timeouts.py      # Hard stage timeouts
│   ├── metrics.py       # LatencyTracker / percentiles
│   ├── server.py        # WebSocket API
│   └── stages/          # capture, vad, stt, llm, tts
├── static/index.html
└── tests/
```

## Tests

```bash
pytest -q
```
