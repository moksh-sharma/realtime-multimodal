from __future__ import annotations

import asyncio
import uuid
from typing import Any, AsyncIterator, Callable, Awaitable

from rtvoice.config import Settings, get_settings
from rtvoice.degradation import DegradationPolicy
from rtvoice.metrics import LatencyTracker
from rtvoice.models import DegradationLevel, PipelineEventType, PipelineResult
from rtvoice.stages import capture, llm, stt, tts, vad
from rtvoice.timeouts import StageTimeoutError, with_timeout


EventCallback = Callable[[dict[str, Any]], Awaitable[None]] | None


class VoicePipeline:
    """
    Real-time multimodal turn processor.

    Critical path: capture → VAD → STT final → LLM (stream) → TTS (stream).
    Partial STT and LLM tokens emit early for perceived latency.
    """

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    async def run_turn(
        self,
        audio_input: bytes | None = None,
        *,
        session_id: str | None = None,
        on_event: EventCallback = None,
    ) -> PipelineResult:
        sid = session_id or str(uuid.uuid4())[:8]
        budgets = self.settings.stage_budgets
        tracker = LatencyTracker(sid, budgets, self.settings.e2e_budget_ms)
        policy = DegradationPolicy(cache_enabled=self.settings.fallback_cache_enabled)
        events: list[dict[str, Any]] = []
        audio_chunks: list[bytes] = []
        transcript = ""
        response_text = ""
        ttft_ms: float | None = None

        async def emit(payload: dict[str, Any]) -> None:
            events.append(payload)
            if on_event:
                await on_event(payload)

        try:
            overall_task = asyncio.create_task(
                self._run_stages(
                    audio_input,
                    tracker,
                    policy,
                    emit,
                    audio_chunks_ref=audio_chunks,
                    text_out_ref=lambda: (transcript, response_text),
                )
            )
            try:
                result_tuple = await with_timeout(
                    overall_task,
                    "e2e",
                    self.settings.e2e_timeout_ms,
                )
                transcript, response_text = result_tuple
            except StageTimeoutError:
                decision = policy.on_e2e_exceeded()
                await emit(
                    {
                        "type": PipelineEventType.TIMEOUT.value,
                        "stage": "e2e",
                        "reason": decision.reason,
                    }
                )
                await emit(
                    {
                        "type": PipelineEventType.DEGRADED.value,
                        "level": decision.level.value,
                        "reason": decision.reason,
                    }
                )
                response_text = decision.user_message
        except StageTimeoutError as err:
            decision = policy.on_timeout(err, transcript)
            await emit(
                {
                    "type": PipelineEventType.TIMEOUT.value,
                    "stage": err.stage,
                    "timeout_ms": err.timeout_ms,
                }
            )
            await emit(
                {
                    "type": PipelineEventType.DEGRADED.value,
                    "level": decision.level.value,
                    "reason": decision.reason,
                }
            )
            response_text = decision.user_message
        except Exception as exc:  # noqa: BLE001 — top-level pipeline guard
            decision = policy.on_backend_error("pipeline", str(exc))
            response_text = decision.user_message
            await emit({"type": PipelineEventType.ERROR.value, "message": str(exc)})

        # TTFT: first LLM token or first TTS chunk timestamp vs origin
        for ev in events:
            if ev.get("type") in (
                PipelineEventType.LLM_TOKEN.value,
                PipelineEventType.TTS_CHUNK.value,
            ):
                if "elapsed_ms" in ev and ttft_ms is None:
                    ttft_ms = ev["elapsed_ms"]
                break

        report = tracker.build_report(policy.level, ttft_ms=ttft_ms)
        await emit({"type": PipelineEventType.DONE.value, "report": report.to_dict()})

        return PipelineResult(
            transcript=transcript,
            response_text=response_text,
            audio_chunks=audio_chunks,
            report=report,
            events=events,
        )

    async def _run_stages(
        self,
        audio_input: bytes | None,
        tracker: LatencyTracker,
        policy: DegradationPolicy,
        emit: Callable[[dict[str, Any]], Awaitable[None]],
        *,
        audio_chunks_ref: list[bytes],
        text_out_ref: Callable[[], tuple[str, str]],
    ) -> tuple[str, str]:
        s = self.settings
        transcript = ""
        response_parts: list[str] = []

        # --- Capture ---
        tracker.start("capture_buffer")
        frames = await capture.capture_utterance(
            audio_input, buffer_ms=s.capture_buffer_ms, mock=s.mock_backends
        )
        tracker.end("capture_buffer", frames=len(frames))

        # --- VAD (overlaps conceptually with tail of capture) ---
        tracker.start("vad_detect")
        speech_ok = await vad.detect_speech_end(
            frames, budget_ms=s.vad_detect_ms, mock=s.mock_backends
        )
        tracker.end("vad_detect", speech_detected=speech_ok)

        tracker.start("network_ingress")
        await asyncio.sleep(s.network_ingress_ms / 1000.0 * (0.2 if s.mock_backends else 0.05))
        tracker.end("network_ingress")

        # --- STT streaming ---
        tracker.start("stt_partial")
        partials: list[str] = []
        final = ""
        try:
            async for text, is_final in stt.stream_transcribe(frames, mock=s.mock_backends):
                if not is_final:
                    partials.append(text)
                    if len(partials) == 1:
                        tracker.end("stt_partial", partial=text)
                        await emit(
                            {
                                "type": PipelineEventType.STT_PARTIAL.value,
                                "text": text,
                                "elapsed_ms": tracker.elapsed_since_origin(),
                            }
                        )
                    else:
                        await emit({"type": PipelineEventType.STT_PARTIAL.value, "text": text})
                else:
                    final = text
            if not partials:
                tracker.end("stt_partial", skipped=True)
        except asyncio.TimeoutError as exc:
            raise StageTimeoutError("stt_partial", s.stt_timeout_ms) from exc

        tracker.start("stt_final")
        if not final:
            final, partials = await with_timeout(
                stt.transcribe_with_timeout(
                    frames,
                    mock=s.mock_backends,
                    timeout_ms=s.stt_timeout_ms,
                    enable_partial=s.enable_streaming_stt,
                ),
                "stt_final",
                s.stt_timeout_ms,
            )
        tracker.end("stt_final", transcript=final)
        transcript = final
        await emit({"type": PipelineEventType.STT_FINAL.value, "text": final})

        # --- Intent (lightweight) ---
        tracker.start("intent")
        await asyncio.sleep(s.intent_ms / 1000.0 * (0.15 if s.mock_backends else 0.05))
        tracker.end("intent")

        if tracker.elapsed_since_origin() > s.e2e_budget_ms:
            decision = policy.on_e2e_exceeded()
            await emit(
                {
                    "type": PipelineEventType.DEGRADED.value,
                    "level": decision.level.value,
                    "reason": decision.reason,
                }
            )
            return transcript, decision.user_message

        # --- LLM streaming ---
        prompt = f"User said: {final}\nReply briefly in one or two sentences."
        tracker.start("llm_ttft")
        tracker.start("llm_total")
        first_token = True
        try:
            async for token in llm.stream_llm(prompt, s):
                if first_token:
                    tracker.end("llm_ttft")
                    first_token = False
                    await emit(
                        {
                            "type": PipelineEventType.LLM_TOKEN.value,
                            "token": token,
                            "elapsed_ms": tracker.elapsed_since_origin(),
                        }
                    )
                else:
                    await emit({"type": PipelineEventType.LLM_TOKEN.value, "token": token})
                response_parts.append(token)
        except Exception as exc:
            decision = policy.on_backend_error("llm", str(exc))
            await emit(
                {
                    "type": PipelineEventType.DEGRADED.value,
                    "level": decision.level.value,
                    "reason": decision.reason,
                }
            )
            return transcript, decision.user_message

        if first_token:
            tracker.end("llm_ttft", empty=True)
        tracker.end("llm_total", tokens=len(response_parts))
        response_text = "".join(response_parts)
        await emit({"type": PipelineEventType.LLM_DONE.value, "text": response_text})

        # Budget check → skip TTS
        span = tracker._spans[-1] if tracker._spans else None  # noqa: SLF001
        if span and span.name == "llm_total" and span.overrun_ms > 0:
            decision = policy.on_budget_warn("llm_ttft", span.overrun_ms)
            if decision:
                await emit(
                    {
                        "type": PipelineEventType.DEGRADED.value,
                        "level": decision.level.value,
                        "reason": decision.reason,
                    }
                )
                return transcript, decision.user_message or response_text

        if policy.level in (DegradationLevel.TEXT_LLM, DegradationLevel.CACHED, DegradationLevel.MINIMAL):
            return transcript, response_text

        # --- TTS streaming ---
        tracker.start("tts_first_chunk")
        first_chunk = True
        try:
            async for chunk in tts.stream_tts(response_text, mock=s.mock_backends):
                if first_chunk:
                    tracker.end("tts_first_chunk", bytes=len(chunk))
                    first_chunk = False
                    await emit(
                        {
                            "type": PipelineEventType.TTS_CHUNK.value,
                            "bytes": len(chunk),
                            "elapsed_ms": tracker.elapsed_since_origin(),
                        }
                    )
                else:
                    await emit({"type": PipelineEventType.TTS_CHUNK.value, "bytes": len(chunk)})
                audio_chunks_ref.append(chunk)
        except asyncio.TimeoutError as exc:
            raise StageTimeoutError("tts_first_chunk", s.tts_timeout_ms) from exc

        if first_chunk:
            tracker.end("tts_first_chunk", empty=True)

        tracker.start("playback_buffer")
        await asyncio.sleep(s.playback_buffer_ms / 1000.0 * (0.2 if s.mock_backends else 0.05))
        tracker.end("playback_buffer")

        return transcript, response_text

    async def stream_turn(
        self,
        audio_input: bytes | None = None,
        *,
        session_id: str | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()

        async def on_event(ev: dict[str, Any]) -> None:
            await queue.put(ev)

        task = asyncio.create_task(
            self.run_turn(audio_input, session_id=session_id, on_event=on_event)
        )

        while True:
            if task.done() and queue.empty():
                break
            try:
                ev = await asyncio.wait_for(queue.get(), timeout=0.05)
                yield ev
            except asyncio.TimeoutError:
                if task.done():
                    break
