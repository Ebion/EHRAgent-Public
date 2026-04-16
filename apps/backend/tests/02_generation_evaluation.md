# RAG Evaluation — Generation Quality

---

## Overview

The generation component is where retrieved context becomes a final answer. Even with perfect retrieval, the LLM can still fail — by hallucinating, ignoring the context, or producing a technically correct but useless response.

**Generation evaluation answers:** Given the right information, did the LLM produce a good answer?

```
[Retrieved Chunks] ──► [Prompt Assembly] ──► [LLM] ──► [Answer]
                                                            │
                          ◄─────────────────────────────────┘
                          Evaluate: Is the answer faithful and relevant?
```

This document covers evaluation of the generation path. For retrieval-side evaluation see `02_retrieval_evaluation.md`.

---

## Faithfulness (Groundedness)

### Core Concept

**Faithfulness** measures whether every claim in the answer is directly supported by the retrieved context. A faithful answer adds no new information beyond what the context provides — it only interprets and summarizes.

> **Analogy:** A witness in court is faithful if they only testify to what they actually saw. The moment they speculate or fill gaps from memory, they become unreliable — even if they happen to be right.

**Why it matters above all other metrics:** An unfaithful answer is a hallucination. It may be fluent, confident, and partially correct — but it cannot be trusted. Faithfulness < 4 is always a FAIL, regardless of how relevant or well-written the answer is.

### Scoring (LLM-as-a-Judge, No Ground Truth Required)

```
SYSTEM: You are evaluating a RAG system's generation for faithfulness.

USER:
## Retrieved Context
{context}

## System Answer
{system_answer}

For each claim in the answer, determine if it is:
  - SUPPORTED: explicitly stated or directly implied by the context
  - UNSUPPORTED: absent from or contradicted by the context

List each claim with its status. Then score overall faithfulness 1–5:
5 = all claims supported
4 = one minor inference beyond context, core is grounded
3 = some claims unsupported but answer is mostly faithful
2 = significant hallucination
1 = answer contradicts or largely ignores the context

Score: [1–5]
Unsupported claims (if any): [list]
```

### Hallucination Taxonomy

Not all hallucinations are equal. Knowing the type guides the fix:

| Type | Description | Example | Fix |
|---|---|---|---|
| **Intrinsic** | Answer contradicts the context | Context says "30 days," answer says "60 days" | Strengthen system prompt: "Never contradict the context" |
| **Extrinsic** | Answer adds facts not in the context | Context has no date; answer states "as of 2024" | Add: "If information is not in the context, say you don't know" |
| **Confident gap-filling** | LLM uses parametric memory to fill missing info | Context incomplete; LLM invents the rest | Increase retrieved chunk count; shorten chunk size |
| **Reasoning error** | Answer follows correct context but draws wrong conclusion | Math error, wrong inference chain | Use chain-of-thought prompt; verify reasoning steps |

### Prompt Engineering Levers for Faithfulness

When faithfulness scores are low, adjust the generation prompt before switching models:

```
# Weak (common failure)
"Answer the user's question using the provided context."

# Strong
"You are a precise assistant. Answer the question using ONLY the information
in the provided context. If the answer is not in the context, respond:
'I don't have enough information to answer that.'
Do not use any external knowledge. Do not speculate."
```

**Additional levers:**
- Add **citation extraction** — force the LLM to quote the specific sentence it drew each claim from
- Use **temperature = 0** for factual RAG — higher temperature increases creative (hallucinated) variation
- Reduce context length — LLMs are more faithful when the relevant chunk is prominent, not buried

---

## Answer Relevance

### Core Concept

**Answer Relevance** measures whether the answer actually addresses what the user asked. An answer can be perfectly faithful (grounded in context) and still be irrelevant if it answers a different question than the one posed.

> **Analogy:** A doctor who perfectly quotes your medical history but answers a question about your knee when you asked about your shoulder has answered faithfully but not relevantly.

### Scoring

```
SYSTEM: You are evaluating a RAG system's answer for relevance.

USER:
## Question
{question}

## Answer
{system_answer}

Does the answer directly address what was asked?

Score 1–5:
5 = fully and directly answers the question
4 = answers the main question, minor aspects missed
3 = partially answers — key part of the question unaddressed
2 = tangentially related but does not answer the question
1 = does not address the question at all

Score: [1–5]
What aspect of the question was not addressed (if any): [description]
```

### Failure Modes

| Symptom | Root Cause | Fix |
|---|---|---|
| Answer addresses a related but different question | Query ambiguous; LLM resolved ambiguity wrong | Add query rewriting step; clarify intent in system prompt |
| Answer too long, buries the direct response | LLM over-explains context before answering | Add: "Answer the question first, then provide supporting detail" |
| Answer says "I don't know" when context has the answer | Faithfulness over-correction; prompt too strict | Soften the "only answer from context" instruction with examples |
| Answer correct but ignores part of a compound question | Multi-part question not decomposed | Break compound questions into sub-queries before retrieval |

---

## Diagnostic Decision Table

| Symptom | Faithfulness | Answer Relevance | Likely Culprit | Priority Fix |
|---|---|---|---|---|
| Plausible but fabricated answer | Low | High | Hallucination — model using parametric memory | Strengthen system prompt, add citation requirement |
| Correct facts, wrong question answered | High | Low | Prompt or query processing failure | Rewrite prompt; add query clarification step |
| Vague, hedge-everything answer | High | Medium | Model over-constrained by faithfulness prompt | Calibrate "I don't know" threshold with few-shot examples |
| Internally contradictory answer | Low | Medium | Context has conflicting chunks | Add conflict detection; surface contradictions to user |
| Answer correct but cites wrong source | Medium | High | Attribution failure, not generation failure | Add citation-extraction post-processing |

---

## Tools

**Automated generation evaluation:**

| Tool | What It Measures | Notes |
|---|---|---|
| **Ragas** | Faithfulness, Answer Relevance, Context Recall | Reference-free and reference-based modes |
| **TruLens** | RAG Triad with per-claim breakdowns | Good for debugging individual failures |
| **Arize Phoenix** | Traces full RAG pipeline with metric overlays | Best for production monitoring |
| **DeepEval** | Faithfulness, hallucination, G-Eval | Highly configurable rubric-based scoring |
