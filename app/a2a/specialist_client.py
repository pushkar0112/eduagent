"""A2A Client communicating with the Question Verification Specialist service."""

from __future__ import annotations

import json
import uuid
from typing import Any

import httpx
from a2a.client import ClientConfig, create_client

from a2a import types
from app.a2a.specialist_schemas import (
    VerificationRequest,
    VerificationResponse,
    VerificationVerdict,
)
from app.config import get_settings
from app.logging_config import get_logger

logger = get_logger(__name__)


class SpecialistClient:
    """Client for discovering, communicating with, and querying the A2A Specialist."""

    def __init__(
        self,
        base_url: str | None = None,
        *,
        timeout_seconds: float | None = None,
        httpx_client: httpx.AsyncClient | None = None,
    ) -> None:
        settings = get_settings()
        self.base_url = (base_url or settings.a2a_specialist_url).rstrip("/")
        self.timeout_seconds = timeout_seconds or settings.a2a_request_timeout_seconds
        self._custom_httpx = httpx_client

    async def get_agent_card(self) -> dict[str, Any]:
        """Fetch the specialist's A2A Agent Card directly via HTTP."""
        card_url = f"{self.base_url}/.well-known/agent-card.json"
        if self._custom_httpx:
            resp = await self._custom_httpx.get(card_url, timeout=self.timeout_seconds)
            resp.raise_for_status()
            return resp.json()

        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            resp = await client.get(card_url)
            resp.raise_for_status()
            return resp.json()

    async def verify_question(self, request_payload: VerificationRequest) -> VerificationResponse:
        """Send a question verification task to the specialist over A2A JSON-RPC.

        Performs:
        1. Agent Card resolution and capability check
        2. A2A protocol SendMessage dispatch with correlation ID
        3. Parses structured JSON response from specialist
        4. Fails safe: Never silently converts network/protocol errors to APPROVED
        """
        logger.info(
            "Sending A2A verification request_id=%s to %s",
            request_payload.request_id,
            self.base_url,
        )

        client_config = ClientConfig()
        if self._custom_httpx:
            client_config = ClientConfig(httpx_client=self._custom_httpx)

        try:
            a2a_client = await create_client(self.base_url, client_config=client_config)
        except Exception as exc:
            logger.error(
                "Failed to connect or resolve A2A agent card at %s: %s", self.base_url, exc
            )
            return VerificationResponse(
                request_id=request_payload.request_id,
                overall_verdict=VerificationVerdict.INSUFFICIENT_EVIDENCE,
                summary=f"A2A connection failure to specialist: {exc}",
                requires_escalation=True,
            )

        message_id = str(uuid.uuid4())
        msg = types.Message(
            message_id=message_id,
            role=types.Role.ROLE_USER,
            parts=[
                types.Part(
                    text=request_payload.model_dump_json(),
                    media_type="application/json",
                )
            ],
        )

        try:
            response_text = ""
            async for stream_res in a2a_client.send_message(
                request=types.SendMessageRequest(message=msg)
            ):
                if stream_res.HasField("message") and stream_res.message.parts:
                    response_text = stream_res.message.parts[0].text
                    break

            if not response_text:
                raise ValueError("Specialist returned an empty A2A response message.")

            data = json.loads(response_text)
            return VerificationResponse.model_validate(data)

        except Exception as exc:
            logger.error("A2A communication error during question verification: %s", exc)
            return VerificationResponse(
                request_id=request_payload.request_id,
                overall_verdict=VerificationVerdict.INSUFFICIENT_EVIDENCE,
                summary=f"A2A communication failure: {exc}",
                requires_escalation=True,
            )
        finally:
            if not self._custom_httpx:
                await a2a_client.close()
