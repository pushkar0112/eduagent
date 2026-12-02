"""Centralized HTTP client communicating with the existing FastAPI backend."""

from __future__ import annotations

from typing import Any

import httpx

from frontend.config import get_frontend_config


class APIError(Exception):
    """Structured error raised when a FastAPI request fails or returns non-2xx."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        error_type: str = "api_error",
        request_id: str | None = None,
        details: Any = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error_type = error_type
        self.request_id = request_id
        self.details = details

    def __str__(self) -> str:
        prefix = f"[HTTP {self.status_code}] " if self.status_code else ""
        return f"{prefix}{self.message}"


class EduAgentAPIClient:
    """Centralized REST client for all EduAgent FastAPI endpoints."""

    def __init__(
        self,
        base_url: str | None = None,
        *,
        teacher_api_key: str | None = None,
        timeout_seconds: float | None = None,
        generation_timeout_seconds: float | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        cfg = get_frontend_config()
        self.base_url = (base_url or cfg.api_base_url).rstrip("/")
        self._teacher_api_key = teacher_api_key.strip() if teacher_api_key else None
        self.timeout_seconds = timeout_seconds or cfg.request_timeout_seconds
        self.generation_timeout_seconds = (
            generation_timeout_seconds or cfg.generation_timeout_seconds
        )
        self._transport = transport

    @property
    def has_teacher_key(self) -> bool:
        return bool(self._teacher_api_key)

    def _headers(self, *, include_teacher_key: bool = False) -> dict[str, str]:
        headers: dict[str, str] = {"Accept": "application/json"}
        if include_teacher_key and self._teacher_api_key:
            headers["X-Teacher-API-Key"] = self._teacher_api_key
        return headers

    def _request(
        self,
        method: str,
        path: str,
        *,
        include_teacher_key: bool = False,
        timeout: float | None = None,
        json_body: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
        files: dict[str, Any] | None = None,
        data: dict[str, Any] | None = None,
    ) -> Any:
        url = f"{self.base_url}{path}"
        eff_timeout = timeout or self.timeout_seconds
        client_kwargs: dict[str, Any] = {"timeout": eff_timeout}
        if self._transport is not None:
            client_kwargs["transport"] = self._transport

        try:
            with httpx.Client(**client_kwargs) as client:
                resp = client.request(
                    method,
                    url,
                    headers=self._headers(include_teacher_key=include_teacher_key),
                    json=json_body,
                    params=params,
                    files=files,
                    data=data,
                )
        except httpx.TimeoutException as exc:
            raise APIError(
                f"Request to {path} timed out after {eff_timeout:.0f}s.",
                error_type="timeout_error",
            ) from exc
        except httpx.RequestError as exc:
            raise APIError(
                f"Cannot reach EduAgent backend at {self.base_url}: {exc}",
                error_type="connection_error",
            ) from exc

        if resp.status_code >= 400:
            raise self._parse_error_response(resp)

        if not resp.content:
            return None
        try:
            return resp.json()
        except ValueError as exc:
            raise APIError(
                f"Backend returned non-JSON response on {path}.",
                status_code=resp.status_code,
                error_type="invalid_response",
            ) from exc

    @staticmethod
    def _parse_error_response(resp: httpx.Response) -> APIError:
        message = f"Request failed with status {resp.status_code}."
        error_type = "http_error"
        request_id = None
        details = None
        try:
            payload = resp.json()
            if isinstance(payload, dict):
                if isinstance(payload.get("error"), dict):
                    err = payload["error"]
                    message = err.get("message") or message
                    error_type = err.get("type") or error_type
                    request_id = err.get("request_id")
                    details = err.get("details")
                elif "detail" in payload:
                    detail_val = payload["detail"]
                    message = detail_val if isinstance(detail_val, str) else str(detail_val)
        except ValueError:
            if resp.text:
                message = resp.text[:300]

        return APIError(
            message,
            status_code=resp.status_code,
            error_type=error_type,
            request_id=request_id,
            details=details,
        )

    # ------------------------------------------------------------------ system
    def get_health(self) -> dict[str, Any]:
        return self._request("GET", "/api/health", timeout=10.0)

    def verify_teacher_auth(self) -> dict[str, Any]:
        return self._request("GET", "/api/auth/me", include_teacher_key=True, timeout=10.0)

    # --------------------------------------------------------------- documents
    def list_documents(self, limit: int = 100) -> dict[str, Any]:
        return self._request(
            "GET",
            "/api/documents",
            include_teacher_key=True,
            params={"limit": limit},
        )

    def upload_document(
        self,
        *,
        filename: str,
        file_bytes: bytes,
        subject: str | None = None,
        chapter: str | None = None,
    ) -> dict[str, Any]:
        form_data: dict[str, Any] = {}
        if subject and subject.strip():
            form_data["subject"] = subject.strip()
        if chapter and chapter.strip():
            form_data["chapter"] = chapter.strip()
        return self._request(
            "POST",
            "/api/documents/upload",
            include_teacher_key=True,
            timeout=120.0,
            files={"file": (filename, file_bytes, "application/pdf")},
            data=form_data or None,
        )

    def get_document(self, document_id: str) -> dict[str, Any]:
        return self._request(
            "GET",
            f"/api/documents/{document_id}",
            include_teacher_key=True,
        )

    def delete_document(self, document_id: str) -> dict[str, Any]:
        return self._request(
            "DELETE",
            f"/api/documents/{document_id}",
            include_teacher_key=True,
        )

    # --------------------------------------------------------------------- rag
    def rag_retrieve(
        self,
        *,
        query: str,
        document_id: str | None = None,
        top_k: int | None = None,
        min_score: float | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"query": query}
        if document_id:
            body["document_id"] = document_id
        if top_k is not None:
            body["top_k"] = top_k
        if min_score is not None:
            body["min_score"] = min_score
        return self._request("POST", "/api/rag/retrieve", include_teacher_key=True, json_body=body)

    def rag_ask(
        self,
        *,
        query: str,
        document_id: str | None = None,
        top_k: int | None = None,
        min_score: float | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"query": query}
        if document_id:
            body["document_id"] = document_id
        if top_k is not None:
            body["top_k"] = top_k
        if min_score is not None:
            body["min_score"] = min_score
        return self._request("POST", "/api/rag/ask", include_teacher_key=True, json_body=body)

    # -------------------------------------------------------------- generation
    def preview_generation(
        self,
        *,
        document_id: str,
        chapter_topic: str,
        mcq_count: int = 3,
        descriptive_count: int = 2,
        difficulty: str = "Medium",
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            "/api/generation/preview",
            include_teacher_key=False,
            json_body={
                "document_id": document_id,
                "chapter_topic": chapter_topic,
                "mcq_count": mcq_count,
                "descriptive_count": descriptive_count,
                "difficulty": difficulty,
            },
        )

    def run_generation(
        self,
        *,
        document_id: str,
        chapter_topic: str,
        mcq_count: int = 3,
        descriptive_count: int = 2,
        difficulty: str = "Medium",
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            "/api/generation/run",
            include_teacher_key=True,
            timeout=self.generation_timeout_seconds,
            json_body={
                "document_id": document_id,
                "chapter_topic": chapter_topic,
                "mcq_count": mcq_count,
                "descriptive_count": descriptive_count,
                "difficulty": difficulty,
            },
        )

    def get_generation_result(self, request_id: str) -> dict[str, Any]:
        try:
            return self._request(
                "GET",
                f"/api/generation/{request_id}/result",
                include_teacher_key=False,
            )
        except APIError as exc:
            if exc.status_code != 500:
                raise
            wf = self.get_workflow_state(request_id)
            if "status" not in wf and "workflow_status" in wf:
                wf["status"] = wf["workflow_status"]
            return wf

    def get_generation_agents(self, request_id: str) -> list[dict[str, Any]]:
        try:
            return self._request(
                "GET",
                f"/api/generation/{request_id}/agents",
                include_teacher_key=False,
            )
        except APIError as exc:
            if exc.status_code != 500:
                raise
            wf = self.get_workflow_state(request_id)
            return [item for item in (wf.get("execution_history") or []) if isinstance(item, dict)]

    def get_workflow_state(self, request_id: str) -> dict[str, Any]:
        return self._request(
            "GET",
            f"/api/generation/{request_id}/workflow",
            include_teacher_key=False,
        )

    # --------------------------------------------------------------- approvals
    def list_pending_approvals(self) -> list[dict[str, Any]]:
        return self._request("GET", "/api/approvals/pending", include_teacher_key=True)

    def get_approval_details(self, approval_id: str) -> dict[str, Any]:
        return self._request("GET", f"/api/approvals/{approval_id}", include_teacher_key=True)

    def submit_approval_decision(
        self,
        *,
        approval_id: str,
        decision: str,
        comments: str | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {"decision": decision}
        if comments is not None and comments.strip():
            payload["comments"] = comments.strip()
        return self._request(
            "POST",
            f"/api/approvals/{approval_id}/decision",
            include_teacher_key=True,
            timeout=self.generation_timeout_seconds,
            json_body=payload,
        )

    def get_approval_history(self, approval_id: str) -> list[dict[str, Any]]:
        return self._request(
            "GET",
            f"/api/approvals/{approval_id}/history",
            include_teacher_key=True,
        )

    # -------------------------------------------------------------- automation
    def get_automation_status(self, request_id: str) -> list[dict[str, Any]]:
        return self._request(
            "GET",
            f"/api/automation/status/{request_id}",
            include_teacher_key=True,
        )

    def trigger_delivery(
        self,
        *,
        request_id: str,
        recipient_email: str,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "request_id": request_id,
            "recipient_email": recipient_email.strip(),
        }
        if idempotency_key and idempotency_key.strip():
            payload["idempotency_key"] = idempotency_key.strip()
        return self._request(
            "POST",
            "/api/automation/trigger-delivery",
            include_teacher_key=True,
            json_body=payload,
        )
