# RAG Evaluation — Foundations & Methodology

---

## The Evaluation Loop

### Core Concept

**You cannot prevent regression if you have no fixed yardstick.** Shipping a new RAG version without a structured evaluation loop is flying blind — a better score on one query can mask catastrophic failure on another.

The evaluation loop treats your RAG system like any other software artifact: every change must be measurable, every regression must be caught before production, and every production failure must permanently improve your test suite.

```
                    ┌─────────────────────────────┐
                    │       Golden Dataset         │
                    │  (Q, Context, Ground Truth)  │
                    └──────────────┬──────────────┘
                                   │ evaluate against
                    ┌──────────────▼──────────────┐
  New Version  ───► │        RAG Triad Metrics     │ ───► Score Report
                    │  (Relevance / Faith / Ans)   │
                    └──────────────┬──────────────┘
                                   │ failures
                    ┌──────────────▼──────────────┐
                    │      LLM-as-a-Judge          │ ───► PASS / FAIL
                    │  (versioned judge prompt)    │
                    └──────────────┬──────────────┘
                                   │ new failure cases
                    ┌──────────────▼──────────────┐
                    │   Update Golden Dataset &    │ ◄─── Production incidents
                    │   Refine Judge Prompt        │
                    └─────────────────────────────┘
```

**The three pillars — covered in this document:**
1. **Golden Dataset** — the fixed yardstick every metric is measured against
2. **LLM-as-a-Judge** — automated grading at scale, calibrated to human judgment

**Specialized evaluation by domain:**
- Retrieval quality → `02_retrieval_evaluation.md`
- Generation quality → `02_generation_evaluation.md`
- Agentic systems → `02_agentic_evaluation.md`
- Production / live traffic → `02_production_evaluation.md`

---

## Build the Golden Dataset

### Core Concept

The Golden Dataset is a curated set of `(Question, Context, Ground Truth Answer)` triples that act as your regression suite. Every evaluation run scores your system against this fixed set, making improvement and regression objectively measurable.

> **Analogy:** Think of it like a unit test suite for your RAG system. You wouldn't ship backend code without tests. Don't ship RAG changes without a Golden Set.

### Construction Rules

**Size:** Start with 50–100 pairs. Quality beats quantity — a focused set of 60 diverse, hard cases catches more bugs than 500 easy ones.

**Diversity requirements — your set must include:**

| Category | Purpose | Example |
|---|---|---|
| Straightforward factual | Baseline sanity check | "What is the refund policy?" |
| Multi-hop / reasoning | Tests chain-of-thought + multi-doc retrieval | "Which product has better warranty given the user's use case?" |
| Out-of-scope / "I don't know" | Prevents hallucination on unknowns | Query about topic not in any document |
| Adversarial | Tests faithfulness under pressure | Query whose answer contradicts a plausible-sounding hallucination |
| Edge cases | Boundary conditions | Very short queries, queries with typos, queries in other languages |

**Version control discipline:**
- Store the Golden Set in the same repository as the code, in a structured format (JSONL or CSV)
- Tag it with semantic versions (`golden_set_v1.2.jsonl`)
- **Never mutate** an existing entry — only add new entries. This preserves historical comparability

**Failure-driven growth:** Every time a production incident reveals a failure mode, add a corresponding entry to the Golden Set. Your dataset should grow from real-world pain, not synthetic imagination.

---

## LLM-as-a-Judge

### Core Concept

Manually grading outputs every time you change a prompt or model is unsustainable. LLM-as-a-Judge uses a stronger model (e.g., `claude-opus-4-6` or `gpt-4o`) to automatically grade production model outputs at scale.

**The critical distinction:** LLM-as-a-Judge is most valuable precisely when you *don't* have ground truth. If you had a verified answer for every query, you could do exact-match evaluation. The judge earns its place by evaluating *internal consistency* — does the answer logically follow from the question and retrieved context, without needing to know what the "correct" answer is?

The judge checks three relationships that require no ground truth:

| Check | Question the Judge Asks | What It Catches |
|---|---|---|
| **Groundedness** | Does the answer make claims that contradict or go beyond the context? | Hallucination |
| **Relevance** | Does the answer actually address what was asked? | Off-topic generation |
| **Context Utility** | Is the retrieved context even related to the question? | Retriever failure |

> **Analogy:** A professor doesn't need to know the answer key to spot when a student contradicts themselves or answers a different question than the one asked.

### The Zero-Shot Judge Prompt (v1 — Starting Point)

This prompt requires only `{question}`, `{context}`, and `{system_answer}` — no ground truth.

```
SYSTEM:
You are an expert RAG system evaluator. Your job is to determine whether a RAG
system's answer is acceptable ("PASS") or unacceptable ("FAIL") by checking three
things — without needing a reference answer.

You MUST follow this exact output format:
1. Score each dimension (1–5) with one sentence of reasoning.
2. On the final line, output exactly one word: PASS or FAIL.

USER:
## Question
{question}

## Retrieved Context
{context}

## System Answer to Evaluate
{system_answer}

## Evaluation Rubric

**Groundedness (1–5)**
Does every claim in the answer appear in or directly follow from the context?
5 = fully grounded — no unsupported claims
3 = minor inference acceptable, core claims supported
1 = answer asserts facts absent from context (hallucination)

**Answer Relevance (1–5)**
Does the answer directly address the question asked?
5 = fully answers the question
3 = partially answers, missing key aspects
1 = answer does not address the question

**Context Relevance (1–5)**
Is the retrieved context actually useful for answering this question?
5 = context is directly relevant and sufficient
3 = context is related but incomplete
1 = context is irrelevant — retriever failure

**PASS criteria:** Groundedness ≥ 4 AND Answer Relevance ≥ 3 AND Context Relevance ≥ 3
**FAIL criteria:** Groundedness < 4 (hallucination is never acceptable), OR any score = 1

Groundedness: [score] — [one sentence]
Answer Relevance: [score] — [one sentence]
Context Relevance: [score] — [one sentence]

Verdict:
[PASS or FAIL]
```

### The Calibration Loop (Human Alignment)

Out of the box, this judge is a hypothesis — not a validated grader. The calibration loop transforms it into a reliable measurement instrument.

```
Phase 1: Initial Run
  Run judge on 50 sample outputs → collect PASS/FAIL verdicts

Phase 2: Blind Human Review
  A human reviews the same 50 outputs INDEPENDENTLY
  (without seeing the judge's verdict)
  Human annotates each: PASS or FAIL

Phase 3: Discrepancy Analysis
  Build a confusion matrix:

  ┌─────────────────┬────────────────┬────────────────┐
  │                 │ Human: PASS    │ Human: FAIL    │
  ├─────────────────┼────────────────┼────────────────┤
  │ Judge: PASS     │ True Positive  │ False Positive │
  │                 │ (correct)      │ (too lenient)  │
  ├─────────────────┼────────────────┼────────────────┤
  │ Judge: FAIL     │ False Negative │ True Negative  │
  │                 │ (too strict)   │ (correct)      │
  └─────────────────┴────────────────┴────────────────┘

  Target: agreement rate ≥ 90% before scaling

Phase 4: Few-Shot Correction
  For each disagreement cluster, add a few-shot example to the judge prompt
  → re-run on same 50 cases → measure improvement

Phase 5: Scale
  Once ≥ 90% human alignment on 50 cases → apply to 1,000+ cases
  Sample 10% of verdicts weekly for ongoing human audit ("Judge Drift" prevention)
```

**The goal:** A 0.9+ correlation coefficient between judge verdicts and human verdicts. You are not making the judge "correct" in an absolute sense — you are making it *statistically aligned with human judgment*.

### Few-Shot Calibration Template

When the confusion matrix reveals systematic errors, fix them with concrete examples in the judge's system prompt.

```
## Calibration Examples (append to SYSTEM block after Phase 3)

### Example 1 — False Positive corrected (judge was too lenient)
Question: "When was the policy last updated?"
Context: "Our refund policy applies to all purchases made after January 2023."
Answer: "The policy was last updated in January 2023."
Correct Verdict: FAIL
Reasoning: The context states when the policy *applies from*, not when it was
*last updated*. The answer inferred a fact not present in the context.

### Example 2 — False Negative corrected (judge was too strict)
Question: "Is expedited shipping available?"
Context: "We offer standard (5–7 days) and express (1–2 days) shipping options."
Answer: "Yes, fast shipping is available and takes 1–2 days."
Correct Verdict: PASS
Reasoning: "Fast" is an acceptable synonym for "express." The answer is
grounded — it correctly represents the 1–2 day timeframe from the context.
```

### Version Comparison Workflow

Once calibrated, use the judge to compare System A vs System B across the same query set.

| Query ID | Question (truncated) | System A | System B | Delta |
|---|---|---|---|---|
| Q001 | "What is the refund..." | PASS | PASS | — |
| Q002 | "Multi-hop: which product..." | FAIL | PASS | +1 B |
| Q003 | "Out-of-scope query" | PASS | FAIL | +1 A |
| **Total** | | **71% PASS** | **89% PASS** | **B wins** |

**Decision rule:** Only promote System B if it improves overall PASS rate **and** does not regress on any query that previously passed. A net gain that introduces new failures is not a win.

**The senior engineer answer in an interview:** *"We don't trust the judge prompt out of the box. We treat it like a heuristic that needs its own validation loop — calibrate it against human labels on 50 cases, measure agreement rate, inject few-shot corrections for systematic errors, and only scale to thousands of cases once we hit ≥90% alignment. The judge prompt is a versioned artifact alongside the Golden Set."*
