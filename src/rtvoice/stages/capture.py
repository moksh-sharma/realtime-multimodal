from __future__ import annotations

import asyncio
from dataclasses import dataclass


@dataclass
class AudioFrame:
    pcm_bytes: bytes
    duration_ms: int
    is_speech: bool = False


async def capture_utterance(
    audio_input: bytes | None,
    *,
    buffer_ms: int,
    mock: bool,
) -> list[AudioFrame]:
    """
    Simulate microphone ring buffer + utterance chunking.
    In production: WebRTC / PyAudio with 20ms frames.
    """
    if mock or audio_input is None:
        await asyncio.sleep(buffer_ms / 1000.0 * 0.3)
        fake_pcm = b"\x00" * 3200  # ~100ms @ 16kHz mono 16-bit
        return [AudioFrame(pcm_bytes=fake_pcm, duration_ms=buffer_ms, is_speech=True)]
    # Real path: treat provided WAV/raw as single utterance
    await asyncio.sleep(0.02)
    return [AudioFrame(pcm_bytes=audio_input, duration_ms=max(80, len(audio_input) // 32), is_speech=True)]
