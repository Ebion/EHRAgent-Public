# RAG Evaluation — Agentic Systems

---

## Overview

Standard RAG evaluation assumes a linear pipeline: query → retrieval → generation → response. A single "is the answer correct?" metric works because there is only one path.

Agentic systems break this assumption entirely. An agent may call tools, branch conditionally, spawn sub-agents, loop, or fail silently mid-graph. A correct final answer can be reached via an inefficient or fragile path. A wrong final answer could have failed at any one of a dozen steps.

**Agentic evaluation answers:** Did the agent reach the right goal, via the right path, with the right tools, efficiently?

```
[Query]
   │
   ▼
[Plan Step] ──► [Tool Call A] ──► [Tool Call B] ──► [Synthesize] ──► [Answer]
                     │
                     ▼
                [Sub-Agent] ──► [Tool Call C] ──► [Return to Parent]
```

You need metrics that instrument *every edge* of the graph, not just the terminal node.

---

## The Three Agentic Metrics

### 1. Success Rate

**What it measures:** Did the agent reach the intended final state — the correct tool, the correct answer, the intended terminal node?

**Why end-to-end correctness is not enough:**
- An agent can produce a correct-sounding answer without calling the required tool (parametric memory leak)
- An agent can call the right tool but fail to incorporate its output into the final answer
- Multi-hop tasks can be "correct" for the wrong reason if intermediate steps are wrong

**How to measure:**

Define success criteria per query type in your Golden Set:

```jsonl
{
  "query": "Book a meeting with Alice for Tuesday at 3pm",
  "success_criteria": {
    "required_tool": "calendar.create_event",
    "required_args": {"attendee": "Alice", "day": "Tuesday", "time": "15:00"},
    "terminal_state": "confirmation_message_returned"
  }
}
```

Track across versions: `success_rate_v1 = 71%`, `success_rate_v2 = 89%`

**Watch for partial success:** Agent gives a confident answer but never called the required tool. This is a success_rate = 0 case even if the answer sounds correct.

---

### 2. Path Efficiency

**What it measures:** How many steps / tool calls did the agent take to reach the answer?

**Why it matters:** If version 1 solves a problem in 5 steps and version 2 takes 15, version 2 is 3× more expensive, slower, and almost certainly less robust — even if both reach the correct final answer. Efficiency regression is a silent killer in production.

**Metrics to track:**

| Metric | Description | Alert Threshold |
|---|---|---|
| `mean_steps` | Average tool calls per completed task | > 20% increase vs. previous version |
| `max_steps` | Maximum steps observed across all runs | Hard cap — infinite loops are `max_steps exceeded` |
| `step_distribution` | Histogram of steps per query category | Multi-modal distribution = agent takes different paths on same query type |
| `abandoned_rate` | % of runs that hit step limit without finishing | Any > 0% warrants investigation |

**How to instrument:**

```python
# Log every tool call with metadata
{
  "run_id": "abc123",
  "step": 4,
  "tool_name": "search_knowledge_base",
  "args": {"query": "refund policy premium"},
  "result_summary": "3 chunks returned",
  "timestamp_ms": 1720000000000
}
```

Compare `mean_steps` per query category between versions — not just overall, because a regression on complex multi-hop queries may be hidden by stable performance on simple queries.

---

### 3. Tool Call Accuracy

**What it measures:** Did the agent invoke the correct tool with the correct arguments in the correct order?

This is the most granular agentic metric and the one that tells you *where* the agent went wrong when success_rate drops.

**Three sub-metrics:**

| Sub-Metric | Description | Example Failure |
|---|---|---|
| **Tool Selection** | Did the agent pick the right tool? | Called `search_web` instead of `search_knowledge_base` |
| **Argument Accuracy** | Did the agent pass correct args? | Hallucinated a user ID, passed wrong date format |
| **Tool Ordering** | Did multi-step tools execute in the right sequence? | Agent tried to update a record before reading it |

**Evaluation approach — compare against expected sequences:**

```
Golden trace for "Get refund status for order #1234":
  Step 1: lookup_order(order_id="1234")         ← must happen first
  Step 2: check_refund_status(order_id="1234")  ← requires step 1's output
  Step 3: format_response(status=...)

Agent trace (actual):
  Step 1: check_refund_status(order_id="1234")  ← FAIL: skipped lookup
  Step 2: lookup_order(order_id="1234")
  Step 3: check_refund_status(order_id="1234")  ← redundant call
```

**What to log:**

```python
{
  "tool_name": "calendar.create_event",
  "expected_args": {"attendee": "Alice", "day": "Tuesday", "time": "15:00"},
  "actual_args":   {"attendee": "Alice", "day": "Tuesday", "time": "3pm"},  # wrong format
  "arg_match": false,
  "failure_type": "hallucinated_format"
}
```

---

## Diagnostic Decision Table

| Symptom | Likely Cause | Metric to Check | Fix |
|---|---|---|---|
| Agent reaches wrong final answer | Wrong tool called or wrong args | Tool Call Accuracy | Improve tool descriptions; add argument validation |
| Agent answers without calling any tool | LLM using parametric memory | Tool Call Accuracy (0 calls logged) | Add: "You MUST use tools to answer — never rely on internal knowledge" |
| Agent loops and hits step limit | Missing exit condition or confused LLM | `max_steps`, `abandoned_rate` | Add explicit stop conditions; reduce tool count per prompt |
| v2 takes 3× more steps than v1 | Prompt regression or tool description changed | `mean_steps` delta | Diff tool descriptions and system prompt between versions |
| Sub-agent returns wrong result silently | No output validation between agent handoffs | Success rate per sub-task | Add assertion checks at each handoff point |
| Multi-hop query always fails at step 3 | Tool output format changed; downstream tool can't parse | Tool ordering trace | Add structured output contracts between tools |

---

## Evaluation Without a Golden Trace

For novel tasks where you don't have expected tool sequences:

**Trajectory scoring via LLM-as-a-Judge:**

```
SYSTEM: You are evaluating an AI agent's execution trace.

USER:
## Task
{task_description}

## Agent Trace
{step_by_step_tool_calls_and_outputs}

## Final Answer
{final_answer}

Evaluate:
1. Did the agent achieve the task goal? (Yes / Partial / No)
2. Were any steps redundant or unnecessary? List them.
3. Were any required steps skipped? List them.
4. Did the agent use the right tools for each step? (Yes / No per step)

Overall efficiency (1–5):
5 = reached goal in minimal steps, all tools correct
1 = significant wasted steps or wrong tools throughout
```

This is especially useful during early development when Golden Traces haven't been curated yet. Combine with the calibration loop from `02_evaluation_foundations.md` to align the judge to human trajectory ratings.
