from __future__ import annotations

import asyncio
from typing import AsyncIterator


def _fake_pcm_chunk(text_fragment: str) -> bytes:
    """Simulate 20ms audio chunk derived from text length."""
    size = 640 + len(text_fragment) * 8
    return b"\x01\x02" * (size // 2)


async def stream_tts(
    text: str,
    *,
    mock: bool,
    chunk_delay_ms: int = 35,
) -> AsyncIterator[bytes]:
    """Streaming TTS: yields PCM chunks. Real: ElevenLabs, Piper, etc."""
    if mock:
        words = text.split()
        if not words:
            words = ["..."]
        for i, word in enumerate(words):
            await asyncio.sleep(chunk_delay_ms / 1000.0)
            yield _fake_pcm_chunk(word if i == 0 else f" {word}")
        return

    await asyncio.sleep(0.05)
    yield _fake_pcm_chunk(text)


async def synthesize_full(text: str, *, mock: bool, timeout_ms: int) -> list[bytes]:
    chunks: list[bytes] = []

    async def _collect():
        async for c in stream_tts(text, mock=mock):
            chunks.append(c)

    await asyncio.wait_for(_collect(), timeout=timeout_ms / 1000.0)
    return chunks
