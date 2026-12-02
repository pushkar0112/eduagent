"""Page 7: 10-Stage Visual Workflow & Telemetry Monitor."""

from __future__ import annotations

import contextlib
import html
import sys
from pathlib import Path
from typing import Any

_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

import streamlit as st

from frontend.api_client import APIError
from frontend.auth import get_api_client, get_role, get_tracked_requests, is_teacher_authenticated
from frontend.components import (
    extract_a2a_details,
    inject_global_styles,
    render_badge,
    render_empty_state,
    render_page_header,
    render_sidebar,
    status_badge_html,
)

st.set_page_config(
    page_title="Workflow Monitor — EduAgent", page_icon=":material/account_tree:", layout="wide"
)
inject_global_styles()
render_sidebar()

render_page_header(
    title="Workflow Monitor",
    subtitle="Real-time 10-stage pipeline trace across RAG retrieval, CrewAI agents, LangGraph, A2A, HITL approval, and email receipt proof.",
    breadcrumb="Pipeline Telemetry",
)

teacher_authed = get_role() == "Teacher" and is_teacher_authenticated()
public_client = get_api_client(allow_teacher_auth=False)
teacher_client = get_api_client(allow_teacher_auth=True)


def _match_agent(agents: list[dict[str, Any]], keywords: tuple[str, ...]) -> dict[str, Any] | None:
    for agent in agents:
        haystack = f"{agent.get('agent_name', '')} {agent.get('role', '')}".lower()
        if any(kw in haystack for kw in keywords):
            return agent
    return None


def _map_agent_state(agent: dict[str, Any] | None, fallback_done: bool) -> tuple[str, str]:
    if agent:
        raw = str(agent.get("status", "")).lower()
        summary = str(agent.get("output_summary") or agent.get("role") or "")[:65]
        if raw in {"completed", "done", "ok", "pass"}:
            return "Completed", summary or "Execution completed"
        if raw in {"running", "in_progress", "started"}:
            return "Running", summary or "In progress"
        if raw in {"failed", "error"}:
            return "Failed", str(agent.get("error_message") or summary or "Agent error")
    return (
        ("Completed", "Output verified in state")
        if fallback_done
        else ("Pending", "Waiting to execute")
    )


def _derive_ten_stages(
    wf: dict[str, Any],
    agents: list[dict[str, Any]],
    approval_history: list[dict[str, Any]] | None,
    automation: list[dict[str, Any]] | None,
    *,
    has_teacher_access: bool,
) -> list[tuple[int, str, str, str]]:
    wf_status = str(wf.get("workflow_status") or "").lower()
    ev_ok = wf.get("evidence_sufficient")
    notes_done = bool(wf.get("study_notes"))
    quiz_done = bool(wf.get("quiz_generation"))
    acc = wf.get("accuracy_review") or {}
    a2a = extract_a2a_details(wf)

    # 1. RAG Retrieval
    if ev_ok is True or notes_done:
        s1 = ("Completed", "Sufficient textbook passages retrieved")
    elif ev_ok is False and wf_status in {"insufficient_evidence", "failed", "escalated"}:
        s1 = ("Failed", "Insufficient evidence found in index")
    else:
        s1 = ("Pending", "Awaiting retrieval")

    # 2. Content Analyst
    s2 = _map_agent_state(_match_agent(agents, ("content", "analyst")), notes_done)
    # 3. Assessment Designer
    s3 = _map_agent_state(_match_agent(agents, ("quiz", "assessment", "creator")), quiz_done)

    # 4. Accuracy Reviewer
    acc_agent = _match_agent(agents, ("accuracy", "reviewer"))
    verdict = str(acc.get("overall_verdict") or "").upper()
    if verdict in {"PASS", "APPROVED"}:
        s4 = ("Completed", f"Verdict: {verdict}")
    elif verdict == "ESCALATE":
        s4 = ("Escalated", "Flagged for escalation")
    elif verdict == "FAIL":
        s4 = ("Failed", "Verdict: FAIL")
    else:
        s4 = _map_agent_state(acc_agent, bool(acc))

    # 5. LangGraph Routing
    rev_text = f"Revisions {wf.get('revision_count', 0)}/{wf.get('maximum_revisions', 2)}"
    if wf_status == "failed":
        s5 = ("Failed", rev_text)
    elif wf_status == "escalated":
        s5 = ("Escalated", rev_text)
    elif wf_status in {"waiting_for_approval", "completed", "approved", "rejected"}:
        s5 = ("Completed", rev_text)
    elif wf_status == "revision_requested":
        s5 = ("Running", rev_text)
    else:
        s5 = ("Pending", rev_text)

    # 6. A2A Verification
    a2a_status = str(a2a.get("status") or "").lower()
    a2a_verdict = str(a2a.get("verdict") or "").upper()
    if a2a.get("conflict_detected"):
        s6 = ("Escalated", "Conflict between reviewer & specialist")
    elif a2a_status in {"completed", "ok", "verified"} or a2a_verdict in {"PASS", "SUPPORTED"}:
        conf = a2a.get("confidence_score")
        s6 = (
            "Completed",
            f"Confidence {float(conf):.2f} · {a2a_verdict or 'Verified'}"
            if conf is not None
            else (a2a_verdict or "Specialist verified"),
        )
    elif a2a_status in {"failed", "error"}:
        s6 = ("Failed", "Specialist call failed")
    elif a2a_status == "running":
        s6 = ("Running", "Consulting specialist")
    else:
        s6 = ("Pending", "Not invoked yet")

    # 7. Teacher Approval
    if wf_status == "waiting_for_approval":
        s7 = ("Awaiting Approval", "Paused at human_approval")
    elif wf_status in {"completed", "approved"}:
        s7 = ("Completed", "Approved by teacher")
    elif wf_status == "rejected":
        s7 = ("Failed", "Rejected by teacher")
    elif wf_status == "escalated":
        s7 = ("Escalated", "Escalated during review")
    elif wf_status == "revision_requested":
        s7 = ("Running", "Returned for revision")
    elif approval_history:
        last_dec = str(approval_history[-1].get("decision", "")).upper()
        s7 = ("Completed", f"Last decision: {last_dec}")
    else:
        s7 = ("Pending", "Not reached")

    # 8-10. n8n Automation, Email Delivery, IMAP Receipt Verification
    if not has_teacher_access:
        s8 = ("Pending", "Requires Teacher auth")
        s9 = ("Pending", "Requires Teacher auth")
        s10 = ("Pending", "Requires Teacher auth")
    elif not automation:
        s8 = ("Pending", "No automation triggered")
        s9 = ("Pending", "No email dispatched")
        s10 = ("Pending", "Awaiting email dispatch")
    else:
        latest_run = automation[0]
        auto_stat = str(latest_run.get("status") or "").lower()
        if auto_stat in {"completed", "receipt_verified", "delivered"}:
            s8 = ("Completed", f"n8n exec {latest_run.get('n8n_execution_id') or 'ok'}")
        elif auto_stat in {"failed", "error"}:
            s8 = ("Failed", str(latest_run.get("error_message") or "Automation failed")[:55])
        elif auto_stat in {"triggered", "running"}:
            s8 = ("Running", "n8n workflow active")
        else:
            s8 = ("Pending", auto_stat or "Queued")

        deliveries = latest_run.get("email_deliveries") or []
        if not deliveries:
            s9 = ("Pending", "No delivery row yet")
            s10 = ("Pending", "No verification row yet")
        else:
            d = deliveries[0]
            del_stat = str(d.get("delivery_status") or "").lower()
            if del_stat in {"sent", "delivered", "completed"}:
                s9 = (
                    "Completed",
                    f"To {d.get('recipient_email') or latest_run.get('recipient_email') or 'recipient'}",
                )
            elif del_stat in {"failed", "error"}:
                s9 = ("Failed", str(d.get("error_message") or "SMTP send failed")[:55])
            elif del_stat in {"sending", "queued"}:
                s9 = ("Running", del_stat)
            else:
                s9 = ("Pending", del_stat or "Not sent")

            ver_stat = str(d.get("verification_status") or "").lower()
            if ver_stat in {"verified", "receipt_verified", "completed"}:
                mid = d.get("message_id")
                s10 = (
                    "Completed",
                    f"Msg-ID {str(mid)[:18]}..." if mid else "Inbox receipt confirmed",
                )
            elif ver_stat in {"failed", "error", "not_verified"}:
                s10 = ("Failed", str(d.get("error_message") or "Receipt not confirmed")[:55])
            elif ver_stat in {"verifying", "running"}:
                s10 = ("Running", "Checking inbox")
            else:
                s10 = ("Pending", ver_stat or "Awaiting receipt check")

    return [
        (1, "RAG Retrieval", s1[0], s1[1]),
        (2, "Content Analyst", s2[0], s2[1]),
        (3, "Assessment Designer", s3[0], s3[1]),
        (4, "Accuracy Reviewer", s4[0], s4[1]),
        (5, "LangGraph Routing", s5[0], s5[1]),
        (6, "A2A Verification", s6[0], s6[1]),
        (7, "Teacher Approval", s7[0], s7[1]),
        (8, "n8n Automation", s8[0], s8[1]),
        (9, "Email Delivery", s9[0], s9[1]),
        (10, "IMAP Receipt Verification", s10[0], s10[1]),
    ]


with st.container(border=True):
    tracked = get_tracked_requests()
    known_ids = [item["request_id"] for item in tracked if item.get("request_id")]

    if teacher_authed:
        with contextlib.suppress(Exception):
            for item in teacher_client.list_pending_approvals():
                rid = item.get("request_id")
                if rid and rid not in known_ids:
                    known_ids.append(rid)

    qp_rid = str(st.query_params.get("request_id") or "").strip()
    if qp_rid and st.session_state.get("wm_qp_loaded") != qp_rid:
        with contextlib.suppress(Exception):
            wf_state = public_client.get_workflow_state(qp_rid)
            agents = public_client.get_generation_agents(qp_rid)
            st.session_state["wm_data"] = {
                "workflow": wf_state,
                "agents": agents,
                "approval_history": None,
                "automation": None,
            }
            st.session_state["wm_qp_loaded"] = qp_rid

    c_sel, c_in, c_btn = st.columns([2, 3, 1])
    selected_known = ""
    with c_sel:
        if known_ids:
            selected_known = st.selectbox(
                "Known Requests", options=[""] + known_ids, key="wm_known_select"
            )
        else:
            st.caption("Known Requests")
            st.write("Paste any UUID")
    with c_in:
        request_id = st.text_input(
            "Request ID (UUID)",
            value=selected_known or qp_rid,
            placeholder="e.g., 4cfb6cc7-c8bc-4265-a948-a074596dba94",
            key="wm_request_id_input",
        ).strip()
    with c_btn:
        st.write("")
        st.write("")
        inspect_clicked = st.button(
            "Inspect Pipeline", type="primary", width="stretch", key="wm_inspect_btn"
        )

if inspect_clicked:
    if not request_id:
        st.error("Please enter a Request ID.")
    else:
        try:
            wf_state = public_client.get_workflow_state(request_id)
            agents = public_client.get_generation_agents(request_id)
            app_hist = None
            auto_runs = None
            if teacher_authed:
                with contextlib.suppress(Exception):
                    app_hist = teacher_client.get_approval_history(request_id)
                with contextlib.suppress(Exception):
                    auto_runs = teacher_client.get_automation_status(request_id)
            st.session_state["wm_data"] = {
                "workflow": wf_state,
                "agents": agents,
                "approval_history": app_hist,
                "automation": auto_runs,
            }
        except APIError as exc:
            st.error(f"Could not inspect workflow ({exc.status_code}): {exc.message}")
        except Exception as exc:
            st.error(f"Backend error: {exc}")

data = st.session_state.get("wm_data")
if not data:
    render_empty_state(
        "Pipeline Monitor Ready",
        "Load any generation Request ID above to visualize all 10 execution stages in real time.",
    )
    st.stop()

wf = data["workflow"]
agents = data["agents"] or []
approval_history = data["approval_history"]
automation = data["automation"]

# Refresh teacher-only sub-endpoints if user signed in after loading
if teacher_authed and (approval_history is None or automation is None):
    rid = wf.get("request_id")
    if rid:
        with contextlib.suppress(Exception):
            approval_history = teacher_client.get_approval_history(rid)
        with contextlib.suppress(Exception):
            automation = teacher_client.get_automation_status(rid)

c1, c2, c3, c4 = st.columns([2.2, 1, 1, 1])
with c1:
    st.caption("Chapter Topic")
    st.markdown(f"**{wf.get('chapter_name') or 'N/A'}**")
c2.metric("Evidence Grounding", "Sufficient" if wf.get("evidence_sufficient") else "Limited")
c3.metric("Revision Cycles", f"{wf.get('revision_count', 0)} / {wf.get('maximum_revisions', 2)}")
with c4:
    st.caption("Current State")
    render_badge(wf.get("workflow_status"))

stages = _derive_ten_stages(
    wf,
    agents,
    approval_history,
    automation,
    has_teacher_access=teacher_authed,
)

st.markdown(
    '<div class="edu-section-label">10-Stage Execution Timeline</div>', unsafe_allow_html=True
)
nodes_html = ['<div class="edu-pipeline-grid">']
for step_num, stage_name, state_label, detail_text in stages:
    badge = status_badge_html(state_label, state_label)
    nodes_html.append(
        f'<div class="edu-stage-node">'
        f'<div class="edu-stage-step">Stage {step_num:02d}</div>'
        f'<div class="edu-stage-name">{html.escape(stage_name)}</div>'
        f"<div>{badge}</div>"
        f'<div class="edu-stage-detail">{html.escape(detail_text)}</div>'
        f"</div>"
    )
nodes_html.append("</div>")
st.markdown("".join(nodes_html), unsafe_allow_html=True)

col_left, col_right = st.columns([3, 2])

with col_left:
    with st.container(border=True):
        st.markdown("**CrewAI Agent & Specialist Execution Log**")
        if agents:
            agent_rows = [
                {
                    "Agent": a.get("agent_name"),
                    "Task / Role": a.get("role") or a.get("task_name") or "-",
                    "Status": a.get("status"),
                    "Started": a.get("started_at"),
                    "Completed": a.get("completed_at"),
                    "Summary": a.get("output_summary"),
                }
                for a in agents
            ]
            st.dataframe(agent_rows, width="stretch", hide_index=True)
        else:
            st.caption("No CrewAI agent telemetry rows found.")

    with st.container(border=True):
        st.markdown("**LangGraph Execution Trace (`execution_history`)**")
        history_steps = wf.get("execution_history") or []
        if history_steps:
            formatted = [
                f"{entry.get('agent_name')} ({entry.get('status')})"
                if isinstance(entry, dict)
                else str(entry)
                for entry in history_steps
            ]
            st.write(" -> ".join(f"`{step}`" for step in formatted))
        else:
            st.caption("No LangGraph node transitions recorded yet.")

with col_right:
    with st.container(border=True):
        st.markdown("**Teacher Approval Audit**")
        if not teacher_authed:
            st.info("Sign in as Teacher to view `/api/approvals/{request_id}/history`.")
        elif approval_history:
            st.dataframe(approval_history, width="stretch", hide_index=True)
        else:
            st.caption("No teacher approval decisions recorded.")

    with st.container(border=True):
        st.markdown("**n8n Automation & IMAP Receipt Verification**")
        if not teacher_authed:
            st.info("Sign in as Teacher to view `/api/automation/status/{request_id}`.")
        elif automation:
            for run in automation:
                st.markdown(f"**Execution:** `{run.get('execution_id')}`")
                render_badge(run.get("status"))
                st.caption(
                    f"Recipient: `{run.get('recipient_email') or 'N/A'}` · "
                    f"n8n ID: `{run.get('n8n_execution_id') or '-'}`"
                )
                for delivery in run.get("email_deliveries") or []:
                    st.markdown(
                        f"- Subject: *{delivery.get('subject')}* · "
                        f"Delivery: `{delivery.get('delivery_status')}` · "
                        f"Receipt: `{delivery.get('verification_status')}` · "
                        f"Message-ID: `{delivery.get('message_id') or '-'}`"
                    )
        else:
            st.caption("No automation runs triggered for this request.")
