# Evals

This directory contains all benchmark datasets and auto-saved test results for EHRAgent. There are two evaluation dimensions — **tool selection** (did the agent call the right tool?) and **RAG retrieval** (did the retriever surface the right chunk?).

---

## Directory structure

```
evals/
├─ tool_eval_mini_10.csv        10-question tool-selection benchmark (quick CI check)
├─ tool_eval_full_100.csv       100-question tool-selection benchmark (comprehensive)
├─ rag_benchmark_mini_10.csv    10-question RAG retrieval benchmark
├─ rag_benchmark_full_100.csv   100-question RAG retrieval benchmark
└─ test_results/
   └─ results_<YYYYMMDD_HHMMSS>.csv   Auto-saved per pytest run
```

---

## Running evals

All commands are run from `apps/backend/`.

```bash
# Baseline: 7 hardcoded sanity checks (fast, no CSV)
pytest tests/test_eval_baseline.py -v

# Tool eval — mini (default) or full
pytest tests/test_full_eval.py -v
pytest tests/test_full_eval.py -v --csv full

# RAG retrieval eval — mini (default) or full
pytest tests/test_rag_eval.py -v
pytest tests/test_rag_eval.py -v --csv full

# Everything at once
pytest -v
```

Pass an explicit path to use a custom CSV:

```bash
pytest tests/test_full_eval.py -v --csv path/to/my_cases.csv
pytest tests/test_rag_eval.py -v --csv path/to/my_rag_cases.csv
```

---

## CSV schemas

### Tool eval (`tool_eval_*.csv`)

| Column | Required | Description |
|--------|----------|-------------|
| `Query` | yes | Natural language question sent to the agent |
| `Expected_Tool` | yes | Tool name the agent must call (e.g. `get_lab_results`) |
| `Expected_Fact` | yes | Substring(s) that must appear in the agent's answer. Multiple facts separated by ` / ` |
| `Patient_ID` | no | `p_001`, `p_002`, or empty for general queries |
| `Category` | no | Label for grouping results (e.g. `Labs`, `Guidelines`, `Safety`) |

### RAG benchmark (`rag_benchmark_*.csv`)

| Column | Required | Description |
|--------|----------|-------------|
| `Query` | yes | Question sent directly to the retriever (no LLM involved) |
| `Expected_Fact` | yes | Fact that must appear in the retrieved chunks |
| `Patient_ID` | no | Ignored by the RAG eval (retriever has no patient context) |
| `Expected_Tool` | no | Ignored by the RAG eval |
| `Category` | no | Label for grouping. Rows with `Category = "Cross-tool reasoning"` are auto-marked `xfail` because those answers come from EHR tools, not the guideline index |

---

## How assertions work

### Tool eval

- **Tool selection:** `assert_tool_called(res, expected_tool)` — checks the tool name appears in the `ContextVar` trace recorded during the agent run.
- **Fact presence:** `assert_facts_present(res, expected_facts)` — checks every fact (case-insensitive substring) appears in the agent's final answer.
- **xfail:** If `Expected_Tool` is not in the agent's registered tool list, the test is automatically marked `xfail` so unimplemented tools don't block CI.

### RAG eval

- **Retrieval check:** `rag_fact_present(retrieved, expected_fact)` — normalises both strings (ASCII fold, lowercase, expand `≥`/`≤`, treat `/` as space, strip punctuation) then checks every **token** of the expected fact appears in the retrieved text.
- Token-level matching handles phrasing variation: `"Dapagliflozin and Empagliflozin"` passes if the PDF lists them in reverse order or with trade names between them.
- The RAG eval calls `retrieve_and_format()` directly — no LLM call, no OpenAI API cost.

---

## Architectural decisions

### Two separate benchmarks (tool vs. RAG)

Tool evals require a live OpenAI API call and measure end-to-end agent behaviour (routing, answer quality). RAG evals are offline — they test the retriever in isolation, are free to run, and execute in seconds. Keeping them separate allows fast iteration on the retrieval layer without spending API budget.

### Mini (10-row) vs. full (100-row) sets

The mini set is designed to run in CI on every commit (< 60 s for tool eval, < 5 s for RAG eval). The full set is run manually before releases or after significant changes to prompts, tools, or the RAG pipeline.

### Fuzzy fact matching instead of exact string match

Clinical facts have many equivalent phrasings. Exact matching would make evals brittle and require constant maintenance as the LLM or PDF changes wording. Token-level presence checking ("every word of the expected fact appears somewhere in the answer/retrieved text") is permissive enough to handle paraphrasing while still catching clearly wrong answers.

### xfail for EHR-domain questions in the RAG benchmark

Some benchmark questions (e.g. "Does John Doe have HF comorbidities?") require EHR data, not guideline retrieval. These are marked `xfail` automatically by category so they appear in the report without blocking CI. They serve as a reminder that cross-tool queries require the full agent, not just the retriever.

### xfail for facts from a newer guideline version

Facts from a 2023 ESC Focused Update (e.g. STRONG-HF trial, Finerenone T2DM/CKD indication) will fail retrieval if only the 2021 PDF is indexed. Mark these cases `xfail` in the CSV until the newer PDF is added to `data_rag/`.

---

## Test results

Every pytest run saves a CSV to `test_results/results_<YYYYMMDD_HHMMSS>.csv` with columns:

```
timestamp, test, outcome, duration_s, message
```

The `test_results/` directory is git-ignored. Results are for local analysis only.

---

## Adding new eval cases

1. Add a row to the appropriate CSV file.
2. For tool evals: verify the `Expected_Tool` name matches a registered tool exactly (`known_tools()` in `eval_framework.py` returns the live set).
3. For RAG evals: verify the expected fact is present verbatim (or nearly so) in the indexed PDF before adding — checking with `ctrl+F` in a PDF viewer saves a debugging round-trip.
4. Use the mini CSV for cases that should run in CI; reserve the full CSV for exhaustive coverage.
