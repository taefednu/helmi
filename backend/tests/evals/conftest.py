"""Evals call the real model: run by hand with `pytest -m evals` (they cost money)."""

import statistics

import pytest

LATENCY: dict[str, list[float]] = {"triage": [], "agent": []}


@pytest.fixture(scope="session")
def latencies() -> dict[str, list[float]]:
    return LATENCY


def pytest_terminal_summary(terminalreporter: pytest.TerminalReporter) -> None:
    for name, values in LATENCY.items():
        if values:
            med = statistics.median(values)
            terminalreporter.write_line(f"evals {name}: n={len(values)} median={med:.2f}s")
