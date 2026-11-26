"""Quiz Creator CrewAI Agent."""

from __future__ import annotations

from typing import Any

from crewai import LLM, Agent

from app.agents.prompts import (
    QUIZ_CREATOR_BACKSTORY,
    QUIZ_CREATOR_GOAL,
    QUIZ_CREATOR_ROLE,
)
from app.agents.tools import RAGRetrievalTool
from app.config import Settings, get_settings


def create_quiz_creator_agent(
    rag_tool: RAGRetrievalTool,
    settings: Settings | None = None,
    llm: Any | None = None,
) -> Agent:
    """Create and return the Quiz Creator Agent configured with RAG tools."""
    cfg = settings or get_settings()

    if llm is None and cfg.gemini_configured:
        llm = LLM(
            model=f"gemini/{cfg.gemini_model}",
            api_key=cfg.google_api_key.get_secret_value() if cfg.google_api_key else None,
            temperature=cfg.llm_temperature,
        )

    return Agent(
        role=QUIZ_CREATOR_ROLE,
        goal=QUIZ_CREATOR_GOAL,
        backstory=QUIZ_CREATOR_BACKSTORY,
        tools=[rag_tool],
        llm=llm,
        verbose=True,
        allow_delegation=False,
    )
