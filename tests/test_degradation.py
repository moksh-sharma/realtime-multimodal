from rtvoice.degradation import DegradationPolicy
from rtvoice.models import DegradationLevel
from rtvoice.timeouts import StageTimeoutError


def test_timeout_stt_minimal():
    policy = DegradationPolicy()
    err = StageTimeoutError("stt_final", 900)
    d = policy.on_timeout(err, "")
    assert d.level == DegradationLevel.MINIMAL
    assert "try again" in d.user_message.lower()


def test_timeout_llm_cached():
    policy = DegradationPolicy(cache_enabled=True)
    err = StageTimeoutError("llm_ttft", 500)
    d = policy.on_timeout(err, "hello there")
    assert d.level == DegradationLevel.CACHED


def test_ladder_only_downgrades():
    policy = DegradationPolicy()
    policy.on_timeout(StageTimeoutError("llm_total", 2000), "help me")
    assert policy.level in (DegradationLevel.CACHED, DegradationLevel.TEXT_LLM, DegradationLevel.MINIMAL)
    policy.on_timeout(StageTimeoutError("stt_final", 900), "")
    assert policy.level == DegradationLevel.MINIMAL
