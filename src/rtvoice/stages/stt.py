from __future__ import annotations

import asyncio
from typing import AsyncIterator

from rtvoice.stages.capture import AudioFrame


async def stream_transcribe(
    frames: list[AudioFrame],
    *,
    mock: bool,
    partial_delay_ms: int = 120,
) -> AsyncIterator[tuple[str, bool]]:
    """
    Streaming STT: yields (text, is_final).
    Real: Whisper streaming, Deepgram, etc.
    """
    if mock:
        partials = ["what", "what is", "what is the"]
        final = "what is the weather today"
        for p in partials:
            await asyncio.sleep(partial_delay_ms / 1000.0)
            yield p, False
        await asyncio.sleep(partial_delay_ms / 1000.0 * 0.5)
        yield final, True
        return

    # Placeholder for real STT hook
    yield "transcribed utterance", True


async def transcribe_with_timeout(
    frames: list[AudioFrame],
    *,
    mock: bool,
    timeout_ms: int,
    enable_partial: bool,
) -> tuple[str, list[str]]:
    """Returns (final transcript, partial list)."""
    partials: list[str] = []
    final = ""

    async def _consume():
        nonlocal final
        async for text, is_final in stream_transcribe(frames, mock=mock):
            if not is_final:
                partials.append(text)
            else:
                final = text

    if enable_partial:
        await asyncio.wait_for(_consume(), timeout=timeout_ms / 1000.0)
    else:
        # Fast path: only wait for final
        async for text, is_final in stream_transcribe(frames, mock=mock):
            if is_final:
                final = text
                break
    return final, partials
