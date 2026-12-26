"""
Cecilia FastAPI application.

Exposes a small HTTP interface for the Cecilia orchestration manager.
The manager is created once at application startup so conversation sessions
remain available across requests handled by this application process.
"""

from contextlib import asynccontextmanager
from typing import Any, Optional

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from app.cecilia import CeciliaManager


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Create the shared Cecilia manager when the API starts."""
    app.state.cecilia = CeciliaManager()
    yield


app = FastAPI(
    title="Cecilia",
    description="Multi-agent Executive Assistant",
    version="0.2.0",
    lifespan=lifespan,
)


class ChatRequest(BaseModel):
    """Request body for sending a message to Cecilia."""

    question: str = Field(..., min_length=1, description="The user's question.")
    session_id: Optional[str] = Field(
        default=None,
        description="Existing conversation session ID. Omit to start a session.",
    )
    max_tool_rounds: int = Field(
        default=8,
        ge=1,
        le=20,
        description="Maximum specialist-investigation rounds for this request.",
    )


class ChatResponse(BaseModel):
    """Structured response returned by Cecilia."""

    agent: str
    response: str
    session_id: str
    model: str
    trace_id: str
    execution_log: list[dict[str, Any]]


@app.get("/")
def home():
    """Return basic application information."""
    return {
        "application": "Cecilia",
        "status": "running",
        "message": "Cecilia is ready.",
    }


@app.get("/health")
def health():
    """Return the API process health status."""
    return {"status": "healthy"}


@app.post("/chat", response_model=ChatResponse)
def chat(payload: ChatRequest, request: Request):
    """Send a question to Cecilia and return her consolidated response."""
    cecilia: CeciliaManager = request.app.state.cecilia

    try:
        return cecilia.ask(
            question=payload.question,
            session_id=payload.session_id,
            max_tool_rounds=payload.max_tool_rounds,
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except Exception as error:
        raise HTTPException(
            status_code=500,
            detail="Cecilia could not complete the request. Check application logs.",
        ) from error


@app.get("/sessions/{session_id}")
def get_session(session_id: str, request: Request):
    """Return the conversation messages retained for a session."""
    cecilia: CeciliaManager = request.app.state.cecilia
    messages = cecilia.conversations.get(session_id)

    if messages is None:
        raise HTTPException(status_code=404, detail="Session not found.")

    serialised_messages = []
    for message in messages:
        content = message.get("content", [])
        if isinstance(content, str):
            safe_content = content
        else:
            safe_content = []
            for block in content:
                if hasattr(block, "model_dump"):
                    safe_content.append(block.model_dump(mode="json"))
                elif isinstance(block, dict):
                    safe_content.append(block)
                else:
                    safe_content.append(str(block))

        serialised_messages.append(
            {"role": message.get("role"), "content": safe_content}
        )

    return {
        "session_id": session_id,
        "messages": serialised_messages,
        "message_count": len(serialised_messages),
    }
