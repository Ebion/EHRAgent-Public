# RAG Evaluation — Production & Live Systems

---

## Overview

Offline evaluation (Golden Set + LLM-as-a-Judge) tells you how a new version performs on known queries in a controlled environment. Production evaluation tells you how it performs on *real users, real queries, and real traffic distributions* — which always differ from your test set.

**Production evaluation answers:** Does the improvement survive contact with real users?

```
Offline (Controlled)                    Online (Live)
─────────────────────                   ─────────────────
Golden Set scoring                      A/B Testing
LLM-as-a-Judge PASS/FAIL       ──►     Shadow Deployment
Version comparison                      User feedback signals
                                        Regression monitoring
```

This document covers evaluation strategies applied to live traffic. For offline methodology see `02_evaluation_foundations.md`.

---

## The Promotion Gate

No version goes to production without passing offline evaluation first. Production evaluation is the *final* validation layer, not a substitute for offline testing.

```
Development change
      │
      ▼
Side-by-Side (LLM Judge) on Golden Set ──► FAIL → iterate
      │ PASS
      ▼
Shadow Deployment (all live traffic, hidden) ──► regressions → iterate
      │ stable after N days
      ▼
A/B Test (10% live traffic) ──► engagement drops → roll back
      │ stable
      ▼
Full Production Promotion
```

---

## Strategy 1: Shadow Deployment

### Core Concept

Run the new version on 100% of live traffic in parallel with the current version — but never show its output to users. Compare outputs offline after the fact.

**This is the lowest-risk production validation.** Users are not exposed to the new version's failures, but you get real-world query distribution data.

```
User Query
    │
    ├──► [System A (current)] ──► Response shown to user
    │
    └──► [System B (new)]     ──► Output stored, never shown
                                       │
                                       └──► LLM Judge comparison (A vs B)
```

### What to Measure in Shadow Mode

| Metric | How to Measure | Alert Condition |
|---|---|---|
| **PASS rate delta** | Run judge on both A and B outputs | B PASS rate < A PASS rate |
| **Faithfulness regression** | Judge groundedness on B vs A | Any drop in faithfulness score |
| **Latency** | P50, P95, P99 response time for B | B P95 > A P95 by > 20% |
| **Error rate** | Null/exception outputs from B | Any > 0% |
| **Coverage on unseen query types** | Cluster live queries, check B performance per cluster | Any cluster showing significant drop |

**Duration:** Run shadow for at least 7 days to capture weekly traffic variation (different query types appear on different days).

---

## Strategy 2: A/B Testing

### Core Concept

Route a percentage of live traffic to the new version and compare measurable outcomes between the two groups. Unlike shadow deployment, users *do* see the new version's output.

**Use only after shadow deployment confirms no regressions.** A/B testing answers the question shadow can't: does the new version produce *better user outcomes*, not just better judge scores?

### Traffic Split Strategy

| Phase | Traffic to B | Duration | Purpose |
|---|---|---|---|
| Canary | 1–5% | 24–48 hours | Catch catastrophic failures before wider exposure |
| A/B | 10–20% | 7–14 days | Statistical significance on engagement metrics |
| Ramp | 50% → 100% | 3–5 days | Gradual full promotion if A/B passes |

**Never go directly to 50/50 — always canary first.**

### Metrics to Track

**Explicit signals (users tell you directly):**
- Thumbs up / thumbs down rate
- Feedback submission rate ("Was this helpful?")
- Citation click-through rate (users verifying sources → trusting the answer)

**Implicit signals (inferred from behavior):**
- **Session abandonment after answer:** User stops asking follow-up questions → either satisfied or gave up
- **Query reformulation rate:** User immediately rephrases the same query → answer didn't satisfy them
- **Conversation length:** Longer conversations after an answer = answer created engagement; shorter = resolved or frustrated

### Statistical Significance

Don't call a winner until you have statistical power. With 10% traffic split:

```
Required sample size depends on:
- Baseline conversion rate (e.g., 40% thumbs-up)
- Minimum detectable effect (e.g., 5% improvement)
- Confidence level (95% standard)

Rule of thumb: 1,000+ responses per variant minimum before drawing conclusions.
```

**Do not stop early because the trend looks good.** Early stopping inflates false positive rates.

---

## Strategy 3: Side-by-Side (LLM Judge)

### Core Concept

Use the calibrated LLM judge to directly compare System A vs System B answers on the same query, producing a head-to-head verdict.

**Best for:** Rapid iteration during development, before any live deployment.

```
# Append to standard judge prompt for comparative evaluation:

## Comparative Evaluation

Answer A: {system_a_answer}
Answer B: {system_b_answer}

Which answer better satisfies the rubric above?
Output one of: A_BETTER / B_BETTER / TIE
Then provide a one-sentence reason.
```

### When to Use Side-by-Side vs. Shadow

| Scenario | Use |
|---|---|
| Iterating on prompt wording | Side-by-Side (fast, no traffic needed) |
| Changing embedding model | Shadow (latency and coverage matter) |
| Changing LLM | Shadow → A/B (user experience matters) |
| Changing reranker | Side-by-Side + offline retrieval metrics |
| Full system upgrade | Shadow → A/B |

---

## Regression Monitoring (Post-Promotion)

### Core Concept

Evaluation doesn't stop when a version ships. Production is a dynamic environment — data drifts, query distributions shift, third-party APIs change. A version that was excellent at launch can quietly degrade.

**Key insight:** The Golden Set is static. Production is not. You need ongoing evaluation against *live* queries.

### What to Monitor

```
Weekly:
  - Sample 10% of live judge verdicts → human audit
  - Track PASS rate trend over time (alert on >5% week-over-week drop)
  - Cluster incoming queries → check if new query types have emerged

Monthly:
  - Run full Golden Set evaluation → compare to launch baseline
  - Review faithfulness scores by query category
  - Check if top-failure patterns match existing few-shot examples in judge prompt
    (if new patterns → update judge prompt)

On every production incident:
  - Add failing query to Golden Set
  - Add failure case as few-shot example in judge prompt
  - Run full Golden Set evaluation to confirm fix doesn't regress other cases
```

### Drift Detection

| Signal | What It Means | Response |
|---|---|---|
| Context Relevance drops without code change | Upstream data source changed; new document format or domain | Re-evaluate chunking and embedding on new data |
| Faithfulness drops suddenly | New query type that LLM handles poorly; or system prompt reached token limit | Check if new query cluster appeared; check prompt length |
| PASS rate stable but thumbs-down rate rises | Judge prompt has drifted from user preferences | Run new human calibration batch on recent queries |
| Latency spikes at P95 | New query type triggers longer retrieval chains | Profile slowest queries; add latency budget per step |

---

## The Full Evaluation Lifecycle

```
1. Build Golden Set (50–100 cases)
         │
2. Calibrate LLM Judge (50 cases, human alignment ≥ 90%)
         │
3. Develop new version
         │
4. Side-by-Side on Golden Set → must win or tie, no regressions
         │
5. Shadow Deployment (7+ days) → no latency or quality regressions
         │
6. A/B Test (1–5% canary → 10–20% A/B → ramp)
         │
7. Full Promotion
         │
8. Ongoing Monitoring → weekly audit, drift detection
         │
9. Production incidents → update Golden Set → update Judge Prompt → restart at step 4
```

**The senior engineer answer in an interview:** *"Evaluation is not a gate you pass once — it's a loop. Every production failure is a gap in the Golden Set. Every judge miscalibration is a gap in the few-shot examples. The system gets more reliable over time because every failure makes the evaluation infrastructure smarter, not just the RAG system itself."*
