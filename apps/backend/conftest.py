"""Root conftest for apps/backend.

- Shared fixtures (ingest) available to all test modules.
- Automatically saves a timestamped CSV (and JUnit XML) to evals/test_results/.
"""

from __future__ import annotations

import csv
import datetime
from pathlib import Path

import pytest

from app.infrastructure.ingest import ingest_all

_RESULTS_DIR = Path(__file__).resolve().parents[2] / "evals" / "test_results"
_TS = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")


@pytest.fixture(scope="session", autouse=True)
def _ingest() -> None:
    """Populate the SQLite DB once per test session."""
    ingest_all()


def pytest_configure(config) -> None:
    _RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    if not getattr(config.option, "junitxml", None):
        config.option.junitxml = str(_RESULTS_DIR / f"results_{_TS}.xml")


def pytest_terminal_summary(terminalreporter, **_kwargs) -> None:
    """Write a CSV summary of all test results after the session completes."""
    rows: list[dict] = []

    for outcome in ("passed", "failed", "error", "skipped", "xfailed", "xpassed"):
        for report in terminalreporter.stats.get(outcome, []):
            # reports from collection errors have no `nodeid`
            node = getattr(report, "nodeid", "")
            # longreprtext holds the failure message; may be an object or string
            longrepr = getattr(report, "longreprtext", None) or getattr(
                report, "longrepr", None
            )
            message = ""
            if longrepr:
                message = str(longrepr).splitlines()[0][:300]

            rows.append(
                {
                    "timestamp": _TS,
                    "test": node,
                    "outcome": outcome,
                    "duration_s": f"{getattr(report, 'duration', 0):.3f}",
                    "message": message,
                }
            )

    if not rows:
        return

    csv_path = _RESULTS_DIR / f"results_{_TS}.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(
            fh, fieldnames=["timestamp", "test", "outcome", "duration_s", "message"]
        )
        writer.writeheader()
        writer.writerows(rows)

    terminalreporter.write_sep("-", f"eval results saved → {csv_path}")
