"""Full eval suite driven by a tool-eval CSV.

By default uses the mini 10-row set.  Pass ``--csv full`` (or an explicit
path) on the pytest command line to switch to the 100-row set.

    # mini (default)
    pytest tests/test_full_eval.py

    # full 100-row set
    pytest tests/test_full_eval.py --csv full

    # explicit path
    pytest tests/test_full_eval.py --csv path/to/my.csv
"""

from __future__ import annotations

import pytest

from app.agent.runner import run_chat
from tests.eval_framework import (
    assert_facts_present,
    assert_tool_called,
    evals_dir,
    known_tools,
    load_csv_cases,
)


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--csv",
        default="mini",
        help=(
            "Which tool-eval CSV to run: 'mini' (10 rows, default), "
            "'full' (100 rows), or an explicit file path."
        ),
    )


def _resolve_csv(option: str):
    if option == "mini":
        return evals_dir() / "tool_eval_mini_10.csv"
    if option == "full":
        return evals_dir() / "tool_eval_full_100.csv"
    from pathlib import Path

    return Path(option)


def _cases(config):
    csv_path = _resolve_csv(config.getoption("--csv", default="mini"))
    return load_csv_cases(csv_path)


def pytest_generate_tests(metafunc: pytest.Metafunc) -> None:
    if "case" in metafunc.fixturenames:
        cases = _cases(metafunc.config)
        metafunc.parametrize("case", cases, ids=[c.id for c in cases])


def test_full_eval(case) -> None:
    if case.expected_tool not in known_tools():
        pytest.xfail(f"Tool '{case.expected_tool}' is not yet implemented.")

    res = run_chat(case.query, patient_id=case.patient_id)
    assert_tool_called(res, case.expected_tool)
    assert_facts_present(res, case.expected_facts)
