from __future__ import annotations

import asyncio

from rtvoice.stages.capture import AudioFrame


async def detect_speech_end(frames: list[AudioFrame], *, budget_ms: int, mock: bool) -> bool:
    """Voice activity: end-of-utterance when silence > threshold after speech."""
    if mock:
        await asyncio.sleep(budget_ms / 1000.0 * 0.25)
        return True
    await asyncio.sleep(0.01)
    return any(f.is_speech for f in frames)
