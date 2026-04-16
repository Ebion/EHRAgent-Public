"""OpenAI Agents SDK wiring (example).

This module creates an `Agent` using the Agents SDK (`openai-agents`), and exposes
helpers used by the API layer / eval runner.

Note:
- This repo previously used `chat.completions` directly.
- We now use `agents.Agent` + `agents.Runner`.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml
from agents import Agent, ModelSettings

from app.agent import tools
from app.core.config import settings

_PROMPTS_PATH = Path(__file__).parent / "prompts.yaml"


@lru_cache(maxsize=1)
def _load_prompts() -> dict:
    return yaml.safe_load(_PROMPTS_PATH.read_text(encoding="utf-8"))


def build_ehr_agent(patient_id: str | None = None) -> Agent:
    """Create the EHR agent, optionally scoped to a specific patient.

    The static base instructions come first (prompt-cache friendly).
    The dynamic patient context is appended at the end only when present.
    """
    p = _load_prompts()["ehr_agent"]

    if patient_id:
        suffix = p["active_patient"].format(patient_id=patient_id)
    else:
        suffix = p["no_active_patient"]

    instructions = p["base"].rstrip() + "\n\n" + suffix.rstrip()

    return Agent(
        name="EHRAgent EHR Agent",
        instructions=instructions,
        model=settings.openai_model,
        model_settings=ModelSettings(tracing_disabled=True),
        tools=[
            tools.resolve_patient_id,
            tools.get_patient_summary,
            tools.get_lab_results,
            tools.get_vitals,
            tools.get_medications,
            tools.get_allergies,
            tools.get_problem_list,
            tools.get_procedures,
            tools.get_encounters,
            tools.get_clinical_notes,
            tools.search_guidelines,
        ],
    )
