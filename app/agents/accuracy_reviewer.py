"""Accuracy Reviewer CrewAI Agent."""

from __future__ import annotations

from typing import Any

from crewai import LLM, Agent

from app.agents.prompts import (
    ACCURACY_REVIEWER_BACKSTORY,
    ACCURACY_REVIEWER_GOAL,
    ACCURACY_REVIEWER_ROLE,
)
from app.config import Settings, get_settings


def create_accuracy_reviewer_agent(
    settings: Settings | None = None,
    llm: Any | None = None,
) -> Agent:
    """Create and return the Accuracy Reviewer Agent."""
    cfg = settings or get_settings()

    if llm is None and cfg.gemini_configured:
        llm = LLM(
            model=f"gemini/{cfg.gemini_model}",
            api_key=cfg.google_api_key.get_secret_value() if cfg.google_api_key else None,
            temperature=0.0,  # Zero temperature for deterministic auditing
        )

    return Agent(
        role=ACCURACY_REVIEWER_ROLE,
        goal=ACCURACY_REVIEWER_GOAL,
        backstory=ACCURACY_REVIEWER_BACKSTORY,
        tools=[],
        llm=llm,
        verbose=True,
        allow_delegation=False,
    )
