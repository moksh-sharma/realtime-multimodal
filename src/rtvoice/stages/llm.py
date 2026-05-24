from __future__ import annotations

import asyncio
import json
from typing import AsyncIterator

import httpx

from rtvoice.config import Settings


async def stream_llm(
    prompt: str,
    settings: Settings,
) -> AsyncIterator[str]:
    """Token stream from Ollama or mock."""
    if settings.mock_backends:
        tokens = [
            "The ",
            "weather ",
            "looks ",
            "clear ",
            "today ",
            "with ",
            "mild ",
            "temperatures.",
        ]
        for t in tokens:
            await asyncio.sleep(0.04)
            yield t
        return

    url = f"{settings.ollama_base_url.rstrip('/')}/api/generate"
    payload = {"model": settings.ollama_model, "prompt": prompt, "stream": True}
    async with httpx.AsyncClient(timeout=settings.llm_timeout_ms / 1000.0) as client:
        async with client.stream("POST", url, json=payload) as resp:
            resp.raise_for_status()
            async for line in resp.aiter_lines():
                if not line:
                    continue
                data = json.loads(line)
                if chunk := data.get("response"):
                    yield chunk
                if data.get("done"):
                    break


async def generate_text(prompt: str, settings: Settings, *, max_tokens: int = 128) -> str:
    parts: list[str] = []
    async for tok in stream_llm(prompt, settings):
        parts.append(tok)
        if len(parts) >= max_tokens:
            break
    return "".join(parts) or "I don't have an answer right now."
