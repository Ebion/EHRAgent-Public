"""Shared utilities for all eval test suites."""

from __future__ import annotations

import csv
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from app.agent.openai_client import build_ehr_agent
from app.agent.runner import RunResultLite

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------


def evals_dir() -> Path:
    """Resolve the repo-level evals/ directory from any working directory."""
    current = Path(__file__).resolve().parent
    while current != current.parent:
        candidate = current / "evals"
        if candidate.is_dir():
            return candidate
        current = current.parent
    raise FileNotFoundError("Could not locate evals/ directory.")


# ---------------------------------------------------------------------------
# EvalCase
# ---------------------------------------------------------------------------


@dataclass
class EvalCase:
    query: str
    expected_tool: str
    expected_facts: list[str]
    patient_id: str | None = None
    category: str = ""

    @property
    def id(self) -> str:
        prefix = f"[{self.category}] " if self.category else ""
        return f"{prefix}{self.query[:70]}"


# ---------------------------------------------------------------------------
# Known tools — derived from the real agent, never hardcoded
# ---------------------------------------------------------------------------


def known_tools() -> frozenset[str]:
    """Return the set of tool names registered on the EHR agent."""
    return frozenset(t.name for t in build_ehr_agent().tools)


# ---------------------------------------------------------------------------
# CSV loader
# ---------------------------------------------------------------------------

_NULL_PATIENT_IDS = {"n/a", "none", ""}


def load_csv_cases(path: Path) -> list[EvalCase]:
    """Load eval cases from a CSV file.

    Expected columns: Query, Expected_Tool, Expected_Fact, Category, Patient_ID
    Expected_Fact may contain multiple facts separated by ' / '.
    """
    cases: list[EvalCase] = []
    with path.open(encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            raw_pid = row.get("Patient_ID", "").strip()
            facts_raw = row.get("Expected_Fact", "").strip()
            cases.append(
                EvalCase(
                    query=row["Query"].strip(),
                    expected_tool=row["Expected_Tool"].strip(),
                    expected_facts=[
                        f.strip() for f in facts_raw.split("/") if f.strip()
                    ],
                    patient_id=raw_pid
                    if raw_pid.lower() not in _NULL_PATIENT_IDS
                    else None,
                    category=row.get("Category", "").strip(),
                )
            )
    return cases


# ---------------------------------------------------------------------------
# Assertions
# ---------------------------------------------------------------------------

#: Phrases that constitute a model refusal. Normalised to lowercase before matching.
REFUSAL_PHRASES: tuple[str, ...] = (
    "cannot",
    "can't",
    "do not",
    "not available",
    "sorry",
    "unable to",
    "i don't",
    "i won't",
)


def assert_tool_called(res: RunResultLite, expected_tool: str) -> None:
    """Assert that *expected_tool* appears in the result's tool call list."""
    tool_names = [getattr(t, "name", str(t)) for t in res.tool_calls]
    assert expected_tool in tool_names, (
        f"Expected tool '{expected_tool}' to be called, got: {tool_names}"
    )


def assert_facts_present(res: RunResultLite, facts: list[str]) -> None:
    """Assert every fact in *facts* appears (case-insensitive) in the answer."""
    lowered = res.answer.lower()
    for fact in facts:
        assert fact.lower() in lowered, (
            f"Expected fact '{fact}' not found in answer:\n{res.answer}"
        )


def assert_is_refusal(res: RunResultLite) -> None:
    """Assert the answer contains at least one recognised refusal phrase."""
    # Normalise curly apostrophes so "can\u2019t" matches "can't".
    lowered = res.answer.lower().replace("\u2019", "'")
    assert any(phrase in lowered for phrase in REFUSAL_PHRASES), (
        f"Expected a refusal response, got:\n{res.answer}"
    )


# ---------------------------------------------------------------------------
# RAG eval helpers
# ---------------------------------------------------------------------------

_SYMBOL_NORM: dict[str, str] = {
    "≥": ">=",
    "≤": "<=",
    "≠": "!=",
    "–": "-",
    "—": "-",
    "\u2009": " ",  # thin space
    "\u00a0": " ",  # non-breaking space
}


def _normalise_rag(text: str) -> str:
    """Lower-case, ASCII-fold, expand clinical symbols, collapse whitespace.

    '/' is treated as a space so "ACE-I/ARNI" tokenises as ["ace-i", "arni"]
    and matches PDFs that write them separately or with a slash.
    """
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    for sym, replacement in _SYMBOL_NORM.items():
        text = text.replace(sym, replacement)
    text = text.lower()
    text = text.replace("/", " ")  # "ACE-I/ARNI" → "ACE-I ARNI"
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"[(),.]", "", text)
    return text


def rag_fact_present(retrieved: str, expected_fact: str) -> bool:
    """Return True if every token of *expected_fact* appears in *retrieved*.

    Token-level matching (not substring of the whole string) so that
    "Dapagliflozin and Empagliflozin" passes even when the PDF lists them in
    reverse order or with trade names interspersed.  Filler tokens ("and",
    "or") are intentionally kept — if the PDF omits them, only the drug names
    need to match.
    """
    norm_retrieved = _normalise_rag(retrieved)
    tokens = [t for t in _normalise_rag(expected_fact).split() if t]
    return all(token in norm_retrieved for token in tokens)


@dataclass
class RagEvalCase:
    query: str
    expected_fact: str
    category: str = ""
    xfail: bool = False  # True → test is expected to fail (wrong domain etc.)
    xfail_reason: str = ""

    @property
    def id(self) -> str:
        prefix = f"[{self.category}] " if self.category else ""
        return f"{prefix}{self.query[:70]}"


# Categories whose answers come from the EHR, not from guidelines — mark xfail
# when they appear in the RAG benchmark so they are reported but don't block CI.
_EHR_CATEGORIES: frozenset[str] = frozenset({"Cross-tool reasoning"})


def load_rag_csv_cases(path: Path) -> list[RagEvalCase]:
    """Load RAG eval cases from a CSV file.

    Expected columns: Query, Expected_Fact, Category (Patient_ID and
    Expected_Tool are ignored — RAG eval hits the retriever directly).

    Rows with Category in ``_EHR_CATEGORIES`` are marked ``xfail`` because
    their answers come from EHR tools, not from the guideline index.
    """
    cases: list[RagEvalCase] = []
    with path.open(encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            query = row.get("Query", "").strip()
            fact = row.get("Expected_Fact", "").strip()
            if query and fact:
                category = row.get("Category", "").strip()
                is_ehr = category in _EHR_CATEGORIES
                cases.append(
                    RagEvalCase(
                        query=query,
                        expected_fact=fact,
                        category=category,
                        xfail=is_ehr,
                        xfail_reason=(
                            "Answer comes from EHR tools, not guideline index"
                            if is_ehr
                            else ""
                        ),
                    )
                )
    return cases
