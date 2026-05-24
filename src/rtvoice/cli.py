from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from rich.console import Console
from rich.table import Table

from rtvoice.budget import compute_budget_table
from rtvoice.config import get_settings
from rtvoice.pipeline import VoicePipeline


console = Console()


def _print_budget_table() -> None:
    settings = get_settings()
    rows = compute_budget_table(settings)
    table = Table(title="End-to-End Latency Budget (ms)")
    table.add_column("Stage")
    table.add_column("Budget", justify="right")
    table.add_column("Parallel?")
    table.add_column("Notes")
    for row in rows:
        if row["stage"].startswith("_"):
            continue
        table.add_row(
            row["stage"],
            str(row["budget_ms"]),
            "yes" if row.get("parallel") else "no",
            row.get("notes", ""),
        )
    console.print(table)
    critical = next(r for r in rows if r["stage"] == "_critical_path_sum")
    console.print(
        f"\n[bold]Critical path sum:[/bold] {critical['budget_ms']} ms  "
        f"[bold]E2E SLA:[/bold] {settings.e2e_budget_ms} ms"
    )


async def _run_once(json_out: Path | None) -> None:
    settings = get_settings()
    pipe = VoicePipeline(settings)
    console.print(f"[dim]session mock={settings.mock_backends} e2e_budget={settings.e2e_budget_ms}ms[/dim]\n")

    result = await pipe.run_turn()

    console.print(f"[cyan]You said:[/cyan] {result.transcript}")
    console.print(f"[green]Assistant:[/green] {result.response_text}")
    console.print(f"[yellow]Degradation:[/yellow] {result.report.degradation.value}")
    console.print(f"[yellow]E2E:[/yellow] {result.report.e2e_ms:.0f}ms (budget {result.report.e2e_budget_ms}ms)")

    stage_table = Table(title="Stage Timings")
    stage_table.add_column("Stage")
    stage_table.add_column("Duration", justify="right")
    stage_table.add_column("Budget", justify="right")
    stage_table.add_column("Overrun", justify="right")
    for span in result.report.spans:
        style = "red" if span.overrun_ms > 0 else ""
        stage_table.add_row(
            span.name,
            f"{span.duration_ms:.0f}",
            str(span.budget_ms) if span.budget_ms else "—",
            f"{span.overrun_ms:.0f}" if span.budget_ms else "—",
            style=style,
        )
    console.print(stage_table)

    if json_out:
        json_out.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "transcript": result.transcript,
            "response": result.response_text,
            "audio_chunks": len(result.audio_chunks),
            "report": result.report.to_dict(),
            "events": result.events,
        }
        json_out.write_text(json.dumps(payload, indent=2))
        console.print(f"\n[dim]Wrote {json_out}[/dim]")


def main() -> None:
    parser = argparse.ArgumentParser(description="Real-time voice pipeline CLI")
    parser.add_argument("--budget", action="store_true", help="Print latency budget table")
    parser.add_argument("--json", type=Path, help="Write session report JSON")
    args = parser.parse_args()

    if args.budget:
        _print_budget_table()
        return

    asyncio.run(_run_once(args.json))


def sim_main() -> None:
    """Run N simulated turns and print p50/p95 E2E."""
    from rtvoice.metrics import percentile

    parser = argparse.ArgumentParser(description="Simulate N pipeline turns")
    parser.add_argument("-n", type=int, default=10, help="Number of turns")
    args = parser.parse_args()

    async def _sim() -> list[float]:
        pipe = VoicePipeline()
        latencies: list[float] = []
        for _ in range(args.n):
            r = await pipe.run_turn()
            latencies.append(r.report.e2e_ms)
        return latencies

    latencies = asyncio.run(_sim())
    console.print(f"Turns: {args.n}")
    console.print(f"E2E p50: {percentile(latencies, 50):.0f} ms")
    console.print(f"E2E p95: {percentile(latencies, 95):.0f} ms")
    console.print(f"E2E max: {max(latencies):.0f} ms")


if __name__ == "__main__":
    main()
