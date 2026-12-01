"""A2A Server exposing the Question Verification Specialist on port 9000."""

from __future__ import annotations

import json
import uuid

from a2a.server.agent_execution import AgentExecutor, RequestContext
from a2a.server.events import EventQueue
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.routes import (
    add_a2a_routes_to_fastapi,
    create_agent_card_routes,
    create_jsonrpc_routes,
)
from a2a.server.tasks import InMemoryTaskStore
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from google.protobuf.json_format import MessageToDict

from a2a import types
from app.a2a.specialist_agent import create_specialist_agent_card
from app.a2a.specialist_executor import SpecialistExecutorLogic
from app.a2a.specialist_schemas import VerificationRequest, VerificationResponse
from app.config import get_settings
from app.logging_config import get_logger

logger = get_logger(__name__)


class SpecialistA2AExecutor(AgentExecutor):
    """Bridge connecting A2A incoming protocol messages to SpecialistExecutorLogic."""

    def __init__(self, logic: SpecialistExecutorLogic | None = None) -> None:
        self.logic = logic or SpecialistExecutorLogic()

    async def execute(self, context: RequestContext, event_queue: EventQueue) -> None:
        """Process incoming A2A message, verify against evidence, and return structured result."""
        user_msg = context.message
        logger.info("Specialist received A2A message id=%s", user_msg.message_id)

        input_text = ""
        for part in user_msg.parts:
            if part.text:
                input_text = part.text
                break

        try:
            raw_data = json.loads(input_text)
            req = VerificationRequest.model_validate(raw_data)
            resp_obj = self.logic.verify_question(req)
        except Exception as exc:
            logger.exception("Error parsing verification request or executing logic")
            resp_obj = VerificationResponse(
                request_id=str(uuid.uuid4()),
                overall_verdict=types.VerificationVerdict.INSUFFICIENT_EVIDENCE
                if hasattr(types, "VerificationVerdict")
                else "INSUFFICIENT_EVIDENCE",  # type: ignore[arg-type]
                summary=f"Specialist execution error: {exc}",
                requires_escalation=True,
            )

        reply_message = types.Message(
            message_id=str(uuid.uuid4()),
            task_id=user_msg.task_id or "",
            context_id=user_msg.context_id or "",
            role=types.Role.ROLE_AGENT,
            parts=[
                types.Part(
                    text=resp_obj.model_dump_json(),
                    media_type="application/json",
                )
            ],
        )
        await event_queue.enqueue_event(reply_message)

    async def cancel(self, context: RequestContext, event_queue: EventQueue) -> None:
        """Cancellation handler."""
        logger.info("Specialist cancellation requested for task=%s", context.task_id)


def create_specialist_app(base_url: str | None = None) -> FastAPI:
    """Factory creating the FastAPI application for the A2A Specialist service."""
    settings = get_settings()
    server_base_url = (
        base_url or settings.a2a_specialist_url or f"http://{settings.a2a_host}:{settings.a2a_port}"
    )

    app = FastAPI(
        title="EduAgent Question Verification Specialist",
        description="Independent A2A specialist service for question fact-checking and contradiction detection",
        version="1.0.0",
    )

    card = create_specialist_agent_card(base_url=server_base_url)
    task_store = InMemoryTaskStore()
    executor = SpecialistA2AExecutor()

    handler = DefaultRequestHandler(
        agent_executor=executor,
        task_store=task_store,
        agent_card=card,
    )

    # A2A spec requires agent card at /.well-known/agent-card.json
    # and many consumers look at /.well-known/agent.json
    card_routes = create_agent_card_routes(agent_card=card, card_url="/.well-known/agent-card.json")
    rpc_routes = create_jsonrpc_routes(request_handler=handler, rpc_url="/rpc")

    add_a2a_routes_to_fastapi(app, agent_card_routes=card_routes, jsonrpc_routes=rpc_routes)

    # Also register alias /.well-known/agent.json
    card_dict = MessageToDict(card, preserving_proto_field_name=False)

    @app.get("/.well-known/agent.json")
    async def get_agent_json_alias() -> JSONResponse:
        return JSONResponse(content=card_dict)

    @app.get("/health")
    async def health_check() -> dict[str, str]:
        return {
            "status": "healthy",
            "service": "Question Verification Specialist",
            "a2a_version": "1.0",
        }

    return app


if __name__ == "__main__":
    import uvicorn

    settings = get_settings()
    logger.info("Starting A2A Specialist server on %s:%s", settings.a2a_host, settings.a2a_port)
    uvicorn.run(
        "app.a2a.specialist_server:create_specialist_app",
        host=settings.a2a_host,
        port=settings.a2a_port,
        factory=True,
        reload=False,
    )
