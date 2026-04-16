# Agent — EHR Tool-Calling Agent

This package wires the OpenAI Agents SDK into a clinician-facing EHR assistant. It owns the system prompt, all tool definitions, and the in-process tracing layer used by evals.

---

## Files

| File | Responsibility |
|------|---------------|
| `openai_client.py` | Builds the `Agent` object; loads and assembles the system prompt |
| `runner.py` | `run_chat()` — the single entry point called by the API layer and evals |
| `tools.py` | All 11 `@function_tool` definitions (EHR queries + RAG search) |
| `prompts.yaml` | System prompt: static base block + dynamic patient suffix templates |
| `constants.py` | `LAB_ALIASES` and `VITAL_ALIASES` lookup tables |
| `trace.py` | `ContextVar`-based in-process tool call recorder |

---

## How a request flows

```
POST /chat  (routes_chat.py)
    │
    ▼
run_chat(query, patient_id, history)   ← runner.py
    │
    ├─ build_ehr_agent(patient_id)     ← openai_client.py
    │       Loads prompts.yaml (cached)
    │       Appends active patient suffix
    │       Returns Agent with 11 tools attached
    │
    ├─ reset_trace()                   clear ContextVar for this request
    │
    ├─ Runner.run_sync(agent, input)   Agents SDK loop
    │       ├─ LLM decides which tool to call
    │       ├─ Tool executes SQL / RAG query  → record() appends to trace
    │       └─ LLM synthesises final answer
    │
    └─ RunResultLite(answer, tool_calls, model)
```

---

## Architectural decisions

### OpenAI Agents SDK instead of manual tool loop

The Agents SDK (`openai-agents`) manages the tool-calling loop, retries, and context window. This removes ~100 lines of boilerplate compared to a hand-rolled `chat.completions` loop, and makes the tool registration declarative (`@function_tool`).

### No text-to-SQL

Every tool executes exactly one hard-coded SQL query. There is no mechanism by which the LLM can influence the SQL string. This prevents prompt-injection-driven data exfiltration and makes each tool's data access auditable by reading a single function.

### Prompt structure: static base + dynamic suffix

```
[static base]          ← same every request → eligible for OpenAI prompt caching
## ACTIVE PATIENT
patient_id = "p_001"   ← appended last; only this part changes per session
```

The static base contains the role definition, core rules, cross-tool reasoning protocol, tool selection guide, lab name aliases, and query examples. It never changes between requests, so it qualifies for prefix caching and avoids re-billing the prompt tokens on every turn.

### ContextVar tracing instead of SDK trace uploader

The Agents SDK can upload traces to OpenAI's trace dashboard. This is disabled (`set_tracing_disabled(True)`) to avoid sending patient data to a third-party endpoint. Instead, `trace.py` records every tool call into a `ContextVar`-backed list. The list is readable synchronously after `Runner.run_sync` returns and is used by eval assertions to verify tool selection without any external dependency.

The `ContextVar` list is mutated in-place (not re-set) to ensure child async tasks see the same object — `ContextVar.set()` inside a child task creates a task-local binding that is never propagated back to the parent.

### Per-word LIKE matching in `resolve_patient_id`

SQLite `LIKE '%john doe%'` fails for `"John A. Doe"`. The tool splits the input name into individual words and generates one `LIKE` clause per word joined with `AND`, so any combination of name parts matches regardless of middle initials or order.

---

## System prompt (`prompts.yaml`)

The prompt has three sections loaded from YAML:

| Key | When used | Content |
|-----|-----------|---------|
| `ehr_agent.base` | Every request | Role, core rules, cross-tool reasoning protocol, tool selection guide, lab aliases, examples |
| `ehr_agent.active_patient` | `patient_id` is set | `## ACTIVE PATIENT\npatient_id = "{patient_id}"` |
| `ehr_agent.no_active_patient` | No patient context | `## ACTIVE PATIENT\n(none — this is a general clinical query)` |

### Cross-tool reasoning

The base prompt includes an explicit 3-step protocol for queries that combine patient data with guideline recommendations (e.g. "Does this patient meet ESC criteria for HFrEF?"):

1. Call the EHR tool first (`get_vitals`, `get_lab_results`, etc.)
2. Call `search_guidelines` with a precise query targeting the specific threshold
3. Synthesise: state whether the patient meets the criteria, citing both the patient value and the guideline source

This prevents the common failure mode where the LLM answers guideline questions from training memory without verifying the patient's actual values.

### `search_guidelines` query tips

The prompt includes a `## SEARCH_GUIDELINES QUERY TIPS` section that instructs the agent to:
- Include the drug class or drug name in the query
- Include measurement units when relevant (`"NT-proBNP cutoff pg/mL"`)
- Name specific conditions and drug indications (`"Finerenone T2DM CKD prevention MRA"`)

This improves RAG retrieval precision because the embedding model matches specific clinical terms better than vague natural language questions.

---

## Tool alias expansion

Two lookup tables in `constants.py` map user-supplied abbreviations to the stored names in the database:

**`LAB_ALIASES`** — e.g. `"hba1c"` → `["hemoglobin a1c", "haemoglobin a1c", "glycated hemoglobin", "a1c"]`

**`VITAL_ALIASES`** — e.g. `"bp"` → `["blood pressure", "systolic blood pressure", "diastolic blood pressure"]`

When a tool receives an abbreviated name (e.g. `lab_name="HbA1c"`), it expands it via the alias table and generates a `LIKE` clause for each alias, joined with `OR`. This means the agent does not need to know the exact stored name and the prompt's `## LAB NAME ALIASES` section serves as a lightweight hint rather than an exhaustive contract.

---

## Adding a new tool

1. Write the function in `tools.py` with `@function_tool`. The docstring is shown to the LLM as the tool description — be specific about when to use it.
2. Add it to the `tools=[...]` list in `build_ehr_agent()` in `openai_client.py`.
3. Add a row to the `## TOOL SELECTION GUIDE` table in `prompts.yaml`.
4. Add at least one eval case to `evals/tool_eval_mini_10.csv` that exercises the tool.

---

## Running the agent standalone

```python
import os
os.environ["OPENAI_API_KEY"] = "sk-..."

from app.agent.runner import run_chat

result = run_chat(
    query="What is the most recent HbA1c for this patient?",
    patient_id="p_001",
)
print(result.answer)
print([t.name for t in result.tool_calls])
```
