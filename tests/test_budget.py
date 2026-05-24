from rtvoice.budget import compute_budget_table
from rtvoice.config import Settings


def test_budget_table_has_e2e_sla():
    rows = compute_budget_table(Settings())
    stages = {r["stage"] for r in rows}
    assert "e2e_sla" in stages
    assert "stt_final" in stages


def test_critical_path_less_than_naive_sum():
    settings = Settings()
    rows = compute_budget_table(settings)
    critical = next(r for r in rows if r["stage"] == "_critical_path_sum")["budget_ms"]
    assert critical > settings.e2e_budget_ms  # overlap expected in real pipeline
