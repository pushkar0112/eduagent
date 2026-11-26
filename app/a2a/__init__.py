"""A2A Specialist integration package."""

from app.a2a.specialist_agent import create_specialist_agent_card
from app.a2a.specialist_client import SpecialistClient
from app.a2a.specialist_executor import SpecialistExecutorLogic
from app.a2a.specialist_schemas import (
    EvidenceItem,
    VerificationRequest,
    VerificationResponse,
    VerificationResult,
    VerificationVerdict,
)
from app.a2a.specialist_server import create_specialist_app

__all__ = [
    "EvidenceItem",
    "SpecialistClient",
    "SpecialistExecutorLogic",
    "VerificationRequest",
    "VerificationResponse",
    "VerificationResult",
    "VerificationVerdict",
    "create_specialist_agent_card",
    "create_specialist_app",
]
