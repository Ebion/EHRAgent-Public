"""Agents SDK runner (example).

This replaces the manual `chat.completions` tool-calling loop with the
OpenAI Agents SDK (`openai-agents`).

We also capture tool usage using RunHooks so tests can assert tool selection.
"""

from __future__ import annotations

import logging
import os

from dataclasses import dataclass

from agents import Runner, set_tracing_disabled

from app.agent.openai_client import build_ehr_agent
from app.agent.trace import get_trace, reset_trace
from app.core.config import settings

logger = logging.getLogger(__name__)

# Disable the Agents SDK trace-upload client at module load time.
# Setting the env var alone is not enough — the SDK initialises its tracer on import.
os.environ["OPENAI_AGENTS_DISABLE_TRACING"] = "1"
set_tracing_disabled(True)


@dataclass
class RunResultLite:
    answer: str
    tool_calls: list[object]
    model: str


def run_chat(
    query: str,
    patient_id: str | None = None,
    history: list[dict] | None = None,
) -> RunResultLite:
    # Ensure the Agents SDK sees the API key in the environment.
    if settings.openai_api_key:
        os.environ.setdefault("OPENAI_API_KEY", settings.openai_api_key)

    agent = build_ehr_agent(patient_id=patient_id)
    logger.info("Agent tools: %s", [t.name for t in agent.tools])

    context = {"patient_id": patient_id} if patient_id else {}

    reset_trace()

    # Build the full input: prior turns + current user message.
    # The Agents SDK accepts a list of {"role", "content"} dicts as input.
    prior = history or []
    sdk_input: list[dict] | str = (
        prior + [{"role": "user", "content": query}] if prior else query
    )

    logger.info(
        "Running query=%r  patient_id=%r  model=%r  history_turns=%d",
        query,
        patient_id,
        settings.openai_model,
        len(prior),
    )
    result = Runner.run_sync(agent, sdk_input, context=context)
    answer = result.final_output_as(str)

    tool_calls = get_trace()
    logger.info("Tools called: %s", [t.name for t in tool_calls] or "(none)")
    logger.info("Answer: %r", answer[:300])

    return RunResultLite(
        answer=answer, tool_calls=tool_calls, model=settings.openai_model
    )
