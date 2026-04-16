import logging
from typing import Annotated

from fastapi import APIRouter, Body, HTTPException

from app.agent.runner import run_chat
from app.infrastructure.db import connect
from app.schemas.chat import ChatRequest, ChatResponse

_EXAMPLES = {
    "ehr_lab": {
        "summary": "EHR lab query (active patient)",
        "value": {
            "patient_id": "p_001",
            "message": "What is the most recent HbA1c for this patient?",
            "history": [],
        },
    },
    "ehr_vitals": {
        "summary": "EHR vitals query",
        "value": {
            "patient_id": "p_001",
            "message": "What has the blood pressure trend been over the last year?",
            "history": [],
        },
    },
    "guideline": {
        "summary": "Guideline query (no patient)",
        "value": {
            "patient_id": None,
            "message": "What is the ESC first-line treatment for HFrEF?",
            "history": [],
        },
    },
    "multi_turn": {
        "summary": "Multi-turn conversation",
        "value": {
            "patient_id": "p_002",
            "message": "Is she on any ACE inhibitors?",
            "history": [
                {"role": "user", "content": "What medications is Karen Wee on?"},
                {
                    "role": "assistant",
                    "content": "Karen Wee is currently on Metformin 500mg twice daily and Lisinopril 10mg once daily.",
                },
            ],
        },
    },
    "cross_tool": {
        "summary": "Cross-tool reasoning (patient + guideline)",
        "value": {
            "patient_id": "p_001",
            "message": "Based on this patient's LVEF, do they meet ESC criteria for HFrEF?",
            "history": [],
        },
    },
}


router = APIRouter()
logger = logging.getLogger(__name__)


@router.get("/health")
def health() -> dict:
    return {"status": "ok"}


@router.get("/patients")
def list_patients() -> list[dict]:
    conn = connect()
    rows = conn.execute(
        "SELECT patient_id, name FROM patients ORDER BY patient_id"
    ).fetchall()
    conn.close()
    return [{"patient_id": r["patient_id"], "name": r["name"]} for r in rows]


@router.post("/chat", response_model=ChatResponse)
def chat(
    payload: Annotated[ChatRequest, Body(openapi_examples=_EXAMPLES)],
) -> ChatResponse:
    """Baseline chat endpoint.

    This does NOT implement EHR logic. It only calls OpenAI to verify connectivity.
    """

    try:
        logger.info(
            f"Chat request: message={payload.message!r}, patient_id={payload.patient_id}"
        )

        result = run_chat(
            query=payload.message,
            patient_id=payload.patient_id,
            history=[{"role": m.role, "content": m.content} for m in payload.history],
        )

        logger.info(f"Model used: {result.model}")
        logger.info(f"Tool calls: {[t.name for t in result.tool_calls]}")
        logger.info(f"Answer: {result.answer[:200]!r}...")

        # For now: include tool usage in the reply for debugging/verification.
        tool_trace = ", ".join([t.name for t in result.tool_calls]) or "(no tools)"
        reply = f"{result.answer}\n\n[tools_used: {tool_trace}]"
        return ChatResponse(reply=reply, model=result.model)
    except Exception as e:
        # Log full traceback so docker logs show the real root cause
        logger.exception("/chat failed")
        raise HTTPException(status_code=500, detail=f"{type(e).__name__}: {e}")
