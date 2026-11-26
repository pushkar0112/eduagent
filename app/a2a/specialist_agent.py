"""A2A Agent Card specification for the Question Verification Specialist."""

from __future__ import annotations

from a2a.utils.constants import TransportProtocol

from a2a import types

SPECIALIST_AGENT_NAME = "Question Verification Specialist"
SPECIALIST_AGENT_DESCRIPTION = (
    "Independent external specialist agent providing rigorous academic question and answer "
    "verification against course textbook evidence, identifying contradictions and ungrounded claims."
)
SPECIALIST_SKILL_ID = "verify_academic_question"
SPECIALIST_SKILL_NAME = "Verify Academic Question"
SPECIALIST_SKILL_DESCRIPTION = (
    "Independently audits academic quiz questions against retrieved textbook passages and citations, "
    "detecting factual support, hallucinations, ambiguity, or contradictory evidence."
)


def create_specialist_agent_card(base_url: str = "http://127.0.0.1:9000") -> types.AgentCard:
    """Build a fully compliant A2A AgentCard for the Question Verification Specialist."""
    clean_base_url = base_url.rstrip("/")
    rpc_url = f"{clean_base_url}/rpc"

    skill = types.AgentSkill(
        id=SPECIALIST_SKILL_ID,
        name=SPECIALIST_SKILL_NAME,
        description=SPECIALIST_SKILL_DESCRIPTION,
        tags=["academic", "quiz", "verification", "rag", "fact-checking"],
        examples=[
            "Verify question: What is the primary purpose of OSPF?",
            "Audit question against retrieved textbook citations",
        ],
        input_modes=["application/json", "text/plain"],
        output_modes=["application/json", "text/plain"],
    )

    capabilities = types.AgentCapabilities(
        streaming=False,
        push_notifications=False,
    )

    provider = types.AgentProvider(
        organization="EduAgent Specialist Network",
        url=clean_base_url,
    )

    return types.AgentCard(
        name=SPECIALIST_AGENT_NAME,
        description=SPECIALIST_AGENT_DESCRIPTION,
        version="1.0.0",
        provider=provider,
        capabilities=capabilities,
        default_input_modes=["application/json"],
        default_output_modes=["application/json"],
        skills=[skill],
        supported_interfaces=[
            types.AgentInterface(
                url=rpc_url,
                protocol_binding=TransportProtocol.JSONRPC,
                protocol_version="1.0",
            )
        ],
    )
