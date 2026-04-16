"""RAG benchmark eval suite.

Tests that ``retrieve_and_format`` returns chunks containing the expected
clinical fact for each query.  Matching is fuzzy — see ``rag_fact_present``
in eval_framework.py.

    # mini (default)
    pytest tests/test_rag_eval.py

    # full 100-row set
    pytest tests/test_rag_eval.py --csv full

    # explicit path
    pytest tests/test_rag_eval.py --csv path/to/my.csv
"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.rag.pipeline import retrieve_and_format
from tests.eval_framework import (
    RagEvalCase,
    evals_dir,
    load_rag_csv_cases,
    rag_fact_present,
)


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--csv",
        default="mini",
        help=(
            "Which RAG-eval CSV to run: 'mini' (10 rows, default), "
            "'full' (100 rows), or an explicit file path."
        ),
    )


def _resolve_csv(option: str) -> Path:
    if option == "mini":
        return evals_dir() / "rag_benchmark_mini_10.csv"
    if option == "full":
        return evals_dir() / "rag_benchmark_full_100.csv"
    return Path(option)


def pytest_generate_tests(metafunc: pytest.Metafunc) -> None:
    if "rag_case" in metafunc.fixturenames:
        option = metafunc.config.getoption("--csv", default="mini")
        cases = load_rag_csv_cases(_resolve_csv(option))
        metafunc.parametrize(
            "rag_case",
            [
                pytest.param(
                    c, marks=[pytest.mark.xfail(reason=c.xfail_reason, strict=False)]
                )
                if c.xfail
                else c
                for c in cases
            ],
            ids=[c.id for c in cases],
        )


def test_rag_retrieval(rag_case: RagEvalCase) -> None:
    retrieved = retrieve_and_format(rag_case.query)
    assert rag_fact_present(retrieved, rag_case.expected_fact), (
        f"Expected fact not found in retrieved chunks.\n"
        f"  Query   : {rag_case.query}\n"
        f"  Expected: {rag_case.expected_fact}\n"
        f"  Retrieved (500 chars):\n{retrieved[:500]}"
    )
