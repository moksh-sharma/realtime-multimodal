import asyncio

import pytest

from rtvoice.timeouts import StageTimeoutError, with_timeout


@pytest.mark.asyncio
async def test_with_timeout_raises_stage_error():
    async def slow():
        await asyncio.sleep(0.2)
        return 1

    with pytest.raises(StageTimeoutError) as exc:
        await with_timeout(slow(), "llm_ttft", 50)
    assert exc.value.stage == "llm_ttft"
    assert exc.value.timeout_ms == 50
