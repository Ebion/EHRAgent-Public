# Future Considerations — Scalable Patient Data Retrieval

This document captures architectural thinking around a known limitation of the current tool-calling design: **patient data is not always stored in the table it semantically belongs to**.

---

## Current System Context

EHRAgent is a clinician-facing EHR assistant built on the OpenAI Agents SDK. A clinician submits a query (optionally scoped to a specific patient), and the agent decides which tools to call, executes them, and synthesises a response.

### Agent pipeline

```
POST /chat  (routes_chat.py)
    │
    ▼
run_chat(query, patient_id, history)   ← runner.py
    │
    ├─ build_ehr_agent(patient_id)     ← openai_client.py
    │       Loads prompts.yaml (static base + active patient suffix)
    │       Returns Agent with 11 tools attached
    │
    ├─ reset_trace()
    │
    ├─ Runner.run_sync(agent, input)   Agents SDK loop
    │       ├─ LLM selects tool(s)
    │       ├─ Tool executes SQL or RAG query → trace recorded
    │       └─ LLM synthesises final answer
    │
    └─ RunResultLite(answer, tool_calls, model)
```

### Data sources

The agent has access to two distinct data sources:

**1. Structured patient database (SQLite)**

Each table holds a specific data domain for a patient. Tools query exactly one table via a hard-coded SQL statement — no text-to-SQL, no dynamic query construction.

| Table | Tool | What it holds |
|-------|------|---------------|
| `patients` | `get_patient_summary` | Demographics (name, DOB, gender) |
| `labs` | `get_lab_results` | Lab results with values, units, reference ranges |
| `vitals` | `get_vitals` | Vital signs (BP, HR, weight, O2 sat, etc.) |
| `medications` | `get_medications` | Medication list with dosage and status |
| `allergies` | `get_allergies` | Allergens, reactions, severity |
| `diagnosis` | `get_problem_list` | Diagnoses and onset dates |
| `procedures` | `get_procedures` | Procedures and dates |
| `encounters` | `get_encounters` | Visit history, providers, reasons |
| `notes` / `note_sections` | `get_clinical_notes` | Free-text clinical notes and discharge summaries |

**2. Clinical guidelines (RAG — BM25 over indexed PDFs)**

The `search_guidelines` tool retrieves relevant excerpts from indexed clinical guideline PDFs (e.g. ESC, ACC) using BM25 via Haystack. This is used for evidence-based questions about treatment thresholds, drug indications, and diagnostic criteria.

### Current tool list (11 tools)

```python
tools=[
    resolve_patient_id,     # name → patient_id lookup
    get_patient_summary,    # demographics
    get_lab_results,        # labs, with alias expansion (HbA1c, eGFR, etc.)
    get_vitals,             # vital signs, with alias expansion (BP, HR, etc.)
    get_medications,        # medication list
    get_allergies,          # allergy list
    get_problem_list,       # diagnoses
    get_procedures,         # procedures
    get_encounters,         # visit/encounter history
    get_clinical_notes,     # free-text notes with optional keyword filter
    search_guidelines,      # BM25 RAG over clinical guideline PDFs
]
```

### Key design constraints

- **No text-to-SQL** — every tool runs a hard-coded SQL query; the LLM cannot influence the query string
- **Tracing disabled** — `set_tracing_disabled(True)` prevents patient data being sent to OpenAI's trace dashboard; tool calls are recorded locally via a `ContextVar` in `trace.py`
- **Prompt caching** — the static base prompt never changes between requests; only the active patient suffix varies, keeping the cacheable prefix as large as possible

---

## The Problem

The structured SQL tools (`get_medications`, `get_allergies`, etc.) each query a single dedicated table. In practice, EHR data is not always that clean:

- An allergy may only be documented in a clinical note ("patient reports allergy to penicillin")
- A medication may only appear in an encounter reason ("follow-up for metformin dose adjustment")
- A diagnosis may be buried in `note_sections.section_text` rather than the `diagnosis` table

When the dedicated table is empty, the current system returns no results — even if the information exists elsewhere in the patient record. There is no fallback.

---

## Recommended Architecture: Two-Layer Retrieval

The structured tools remain the primary path. When they return empty, a second layer searches unstructured text across all tables.

```
Query: "Does this patient have any allergies?"
        │
        ▼
Layer 1: Structured SQL tools  →  allergies table  →  if results: DONE
        │
        │  (empty or incomplete)
        ▼
Layer 2: Unstructured search  →  notes + encounters + visits text  →  extract answer
```

The agent is guided by its system prompt to always fall back to Layer 2 before concluding data is absent.

---

## Three Implementation Options

### Option A — SQLite FTS5 (lowest effort)

SQLite ships with a full-text search engine (FTS5). A virtual table aggregates all free-text columns across every patient-linked table:

```sql
CREATE VIRTUAL TABLE patient_fts USING fts5(
    patient_id UNINDEXED,
    source,       -- "notes", "encounters", "visits"
    source_id,    -- original row identifier for provenance
    content       -- merged text blobs
);
```

A new `search_patient_records(patient_id, query)` tool queries this table and returns ranked matches with their source.

**Pros:** No new dependencies; no index rebuild infrastructure; fast.  
**Cons:** Keyword-only — "PCN allergy" will not match a search for "penicillin".

---

### Option B — Per-Patient Semantic Index (best accuracy)

Extend the existing Haystack/BM25 RAG pipeline to also index patient records. A second index is built alongside the existing `guidelines` index:

```
[guidelines index]       ←  search_guidelines tool        (PDFs)
[patient_records index]  ←  search_patient_records tool   (notes, encounters, visits)
```

Each document chunk carries `patient_id` metadata so retrieval can filter by patient at query time:

```python
# At index time
Document(
    content="Patient reports allergy to penicillin — severe reaction",
    meta={
        "patient_id": "p_001",
        "source": "notes",
        "note_id": "N42",
        "entered_date": "2024-01-15",
    }
)

# At query time
retriever.run(
    query_embedding=embedding,
    filters={"field": "meta.patient_id", "operator": "==", "value": patient_id}
)
```

This mirrors the existing `retrieve_and_format` pattern in `pipeline.py` with an added patient filter.

**Pros:** Handles abbreviations and synonyms; natural extension of existing RAG code.  
**Cons:** Memory scales with patient count; index must be rebuilt when source data changes.

---

### Option C — LLM Extraction at Ingest (cleanest long-term)

When a note or encounter is ingested, run a structured extraction pass that parses mentions of medications, allergies, and diagnoses from free text and populates the structured tables directly.

```
ingest note
    │
    ▼
LLM prompt: "Extract medications, allergies, diagnoses mentioned in this note"
    │
    ▼
INSERT INTO medications / allergies / diagnosis  (with source_note_id provenance)
```

This normalises data at write time so the existing tools remain authoritative and no runtime fallback is needed.

**Pros:** Existing tools stay the single source of truth; no agent-side complexity.  
**Cons:** Extraction errors propagate silently into structured tables; requires re-extraction if notes change; adds ingest latency.

---

## Recommended Path

Given the existing Haystack/BM25 stack, **Option B is the natural extension**:

1. Add a `search_patient_records(patient_id, query)` tool in `tools.py`.
2. Add a patient record indexer in `indexer.py` that reads `notes`, `note_sections`, `encounters`, and `visits` text columns.
3. Update the docstrings on `get_medications`, `get_allergies`, and `get_problem_list` to instruct the LLM to also call `search_patient_records` when those tools return empty.
4. Add a rule to the base prompt in `prompts.yaml`:

   > If a structured tool returns no results, call `search_patient_records` before concluding the data is absent. A negative result from a structured table does not mean the information does not exist.

5. Return source provenance in search results so the agent can inform the clinician whether data came from a structured field or was found in an unstructured note.

---

## What to Avoid

| Pattern | Why |
|---------|-----|
| Text-to-SQL over notes | LLM-generated SQL can be manipulated via prompt injection; already prohibited in this codebase |
| Merging all tools into one search | Structured tools are fast and precise; unstructured search should be a fallback, not the primary path |
| Trusting extraction confidence blindly | If Option C is used, always surface the source note so clinicians can verify |
| Removing structured tools | They remain the preferred path when data is correctly stored; the two layers are complementary |

---

## Relationship to Existing RAG

The current `search_guidelines` tool uses BM25 over indexed PDF guidelines. The proposed `search_patient_records` tool follows the same pattern but targets patient-specific free text. Both tools would share the same indexer, store, and pipeline infrastructure — only the indexed corpus and the metadata filter differ.

See `rag/pipeline.py`, `rag/indexer.py`, and `rag/store.py` for the existing implementation.
