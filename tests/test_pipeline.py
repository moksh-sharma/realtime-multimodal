import pytest

from rtvoice.config import Settings
from rtvoice.models import DegradationLevel, PipelineEventType
from rtvoice.pipeline import VoicePipeline


@pytest.mark.asyncio
async def test_full_turn_mock():
    settings = Settings(mock_backends=True)
    pipe = VoicePipeline(settings)
    result = await pipe.run_turn()

    assert result.transcript
    assert result.response_text
    assert result.report.e2e_ms > 0
    assert result.report.degradation == DegradationLevel.FULL
    assert any(s.name == "stt_final" for s in result.report.spans)


@pytest.mark.asyncio
async def test_streaming_events():
    pipe = VoicePipeline(Settings(mock_backends=True))
    types: list[str] = []
    async for ev in pipe.stream_turn():
        types.append(ev.get("type", ""))
    assert PipelineEventType.STT_PARTIAL.value in types
    assert PipelineEventType.LLM_TOKEN.value in types
    assert PipelineEventType.DONE.value in types


@pytest.mark.asyncio
async def test_tight_e2e_budget_triggers_degradation_or_completion():
    settings = Settings(mock_backends=True, e2e_budget_ms=50)
    result = await VoicePipeline(settings).run_turn()
    assert result.response_text
    assert result.report.e2e_ms > 0
