from __future__ import annotations

import asyncio
from typing import AsyncIterator, TypeVar

T = TypeVar("T")


class StageTimeoutError(asyncio.TimeoutError):
    def __init__(self, stage: str, timeout_ms: int) -> None:
        self.stage = stage
        self.timeout_ms = timeout_ms
        super().__init__(f"Stage '{stage}' exceeded timeout of {timeout_ms}ms")


async def with_timeout(coro, stage: str, timeout_ms: int):
    """Run coroutine with hard cancel on timeout."""
    try:
        return await asyncio.wait_for(coro, timeout=timeout_ms / 1000.0)
    except asyncio.TimeoutError as exc:
        raise StageTimeoutError(stage, timeout_ms) from exc


async def iter_with_timeout(
    aiter: AsyncIterator[T],
    stage: str,
    timeout_ms: int,
    *,
    first_item_only: bool = False,
) -> AsyncIterator[T]:
    """
    Wrap async iterator: each __anext__ must complete within timeout_ms.
    For streaming STT/LLM/TTS, use first_item_only=True on TTFT-bound stages.
    """
    deadline_per_item = timeout_ms / 1000.0
    while True:
        try:
            item = await asyncio.wait_for(aiter.__anext__(), timeout=deadline_per_item)
        except StopAsyncIteration:
            break
        except asyncio.TimeoutError as exc:
            raise StageTimeoutError(stage, timeout_ms) from exc
        yield item
        if first_item_only:
            # After first item, caller may switch to looser total budget
            async for rest in aiter:
                yield rest
            break
