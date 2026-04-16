from pydantic import BaseModel, Field


class ChatMessage(BaseModel):
    role: str = Field(..., description="'user' or 'assistant'")
    content: str


class ChatRequest(BaseModel):
    patient_id: str | None = Field(
        default=None, description="Selected patient identifier (e.g. 'p_001')"
    )
    message: str = Field(..., description="Current user message")
    history: list[ChatMessage] = Field(
        default_factory=list, description="Prior turns in this session"
    )


class ChatResponse(BaseModel):
    reply: str
    model: str
