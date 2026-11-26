"""Live Gemini and CrewAI agent integration test.

Requires GOOGLE_API_KEY / GEMINI_API_KEY. Cleanly skipped if credentials are missing.
"""

from __future__ import annotations

import os

import pytest

from app.config import get_settings


@pytest.fixture
def requires_gemini():
    api_key = os.environ.get("GOOGLE_API_KEY") or os.environ.get("GEMINI_API_KEY")
    if not api_key:
        pytest.skip(
            "GOOGLE_API_KEY / GEMINI_API_KEY is not configured; live agent integration tests skipped."
        )
    return api_key


@pytest.mark.live
def test_live_crewai_agent_kickoff(requires_gemini):
    # This live test executes the 3 CrewAI agents with real Gemini API
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.crew.study_crew import StudyGenerationCrew
    from app.db.base import Base
    from app.rag.service import RAGService

    settings = get_settings()
    engine = create_engine(settings.database_url)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()

    try:
        rag_service = RAGService(session, settings=settings)
        crew_runner = StudyGenerationCrew(rag_service, settings=settings)
        # Use existing indexed document if available
        docs = rag_service.list_documents()
        if not docs:
            pytest.skip("No documents indexed in database for live crew test.")

        notes, quiz, review, records = crew_runner.kickoff(
            document_id=docs[0].id,
            chapter_topic=docs[0].subject or "Computer Networks",
            mcq_count=2,
            descriptive_count=1,
            difficulty="Medium",
        )
        assert notes is not None
        assert quiz is not None
        assert review is not None
        assert len(records) == 3
    finally:
        session.close()
