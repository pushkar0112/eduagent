"""Page 7: End-to-End Workflow, Agent, A2A, and Delivery Monitor."""

from __future__ import annotations

import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

import streamlit as st

from frontend.api_client import APIError
from frontend.auth import get_api_client, get_role, get_tracked_requests, is_teacher_authenticated
from frontend.components import (
    inject_global_styles,
    render_badge,
    render_empty_state,
    render_page_header,
    render_sidebar,
)

st.set_page_config(page_title="Workflow Monitor — EduAgent", page_icon="🔎", layout="wide")
inject_global_styles()
render_sidebar()

render_page_header(
    title="Workflow & Execution Monitor",
    subtitle="Inspect LangGraph state, CrewAI agent executions, A2A verification, teacher approval history, and n8n/email receipt verification.",
    badge_status=get_role().lower(),
    badge_label=f"{get_role()} View",
)

teacher_authed = get_role() == "Teacher" and is_teacher_authenticated()
public_client = get_api_client(allow_teacher_auth=False)
teacher_client = get_api_client(allow_teacher_auth=True)

tracked = get_tracked_requests()
known_ids = [item["request_id"] for item in tracked if item.get("request_id")]

if teacher_authed:
    try:
        for item in teacher_client.list_pending_approvals():
            rid = item.get("request_id")
            if rid and rid not in known_ids:
                known_ids.append(rid)
    except Exception:
        pass

selected_known = ""
if known_ids:
    selected_known = st.selectbox(
        "Select Known Request ID", options=[""] + known_ids, key="wm_known_select"
    )

col_in, col_btn = st.columns([4, 1])
with col_in:
    request_id = st.text_input(
        "Request ID (UUID)",
        value=selected_known,
        placeholder="e.g., 4cfb6cc7-c8bc-4265-a948-a074596dba94",
        key="wm_request_id_input",
    ).strip()
with col_btn:
    st.write("")
    st.write("")
    inspect_clicked = st.button(
        "Inspect Workflow", type="primary", use_container_width=True, key="wm_inspect_btn"
    )

if inspect_clicked:
    if not request_id:
        st.error("Please enter a Request ID.")
    else:
        try:
            wf_state = public_client.get_workflow_state(request_id)
            agents = public_client.get_generation_agents(request_id)
            st.session_state["wm_data"] = {
                "workflow": wf_state,
                "agents": agents,
                "approval_history": teacher_client.get_approval_history(request_id)
                if teacher_authed
                else None,
                "automation": teacher_client.get_automation_status(request_id)
                if teacher_authed
                else None,
            }
        except APIError as exc:
            st.error(f"Could not inspect workflow ({exc.status_code}): {exc.message}")
        except Exception as exc:
            st.error(f"Backend error: {exc}")

data = st.session_state.get("wm_data")
if not data:
    render_empty_state(
        "No Workflow Selected",
        "Select a tracked request or enter any Request ID above to view full pipeline telemetry.",
    )
    st.stop()

wf = data["workflow"]
agents = data["agents"] or []
approval_history = data["approval_history"]
automation = data["automation"]

st.divider()
c1, c2, c3, c4 = st.columns(4)
c1.metric("Chapter", wf.get("chapter_name") or "N/A")
c2.metric("Evidence Sufficient", "Yes" if wf.get("evidence_sufficient") else "No")
c3.metric("Revisions", f"{wf.get('revision_count', 0)} / {wf.get('maximum_revisions', 2)}")
with c4:
    st.write("Workflow Status")
    render_badge(wf.get("workflow_status"))

st.markdown("### Pipeline Stages & History")
history_steps = wf.get("execution_history") or []
if history_steps:
    for idx, entry in enumerate(history_steps, start=1):
        st.markdown(f"{idx}. `{entry}`")
else:
    st.caption("No LangGraph execution steps recorded yet.")

st.markdown("### CrewAI Agent Executions")
if agents:
    agent_rows = [
        {
            "Agent": a.get("agent_name"),
            "Role": a.get("role"),
            "Status": a.get("status"),
            "Started": a.get("started_at"),
            "Completed": a.get("completed_at"),
            "Summary": a.get("output_summary"),
            "Error": a.get("error_message") or "-",
        }
        for a in agents
    ]
    st.dataframe(agent_rows, use_container_width=True, hide_index=True)
else:
    st.caption("No agent execution records found for this request.")

acc = wf.get("accuracy_review") or {}
a2a = acc.get("specialist_verification") or {}
st.markdown("### A2A Specialist Verification")
if a2a:
    ac1, ac2, ac3, ac4 = st.columns(4)
    ac1.metric("Specialist", a2a.get("specialist_name") or "N/A")
    ac2.metric("Verdict", a2a.get("verdict") or "N/A")
    ac3.metric("Status", a2a.get("status") or "N/A")
    ac4.metric(
        "Confidence",
        a2a.get("confidence_score") if a2a.get("confidence_score") is not None else "N/A",
    )
    if a2a.get("task_id"):
        st.caption(f"A2A Task ID: `{a2a.get('task_id')}`")
else:
    st.caption("No A2A specialist verification metadata attached yet.")

col_app, col_auto = st.columns(2)

with col_app:
    st.markdown("### Teacher Approval History")
    if not teacher_authed:
        st.info("Sign in as Teacher to view `GET /api/approvals/{request_id}/history`.")
    elif approval_history:
        st.dataframe(approval_history, use_container_width=True, hide_index=True)
    else:
        st.caption("No approval decisions recorded.")

with col_auto:
    st.markdown("### n8n & Email Receipt Status")
    if not teacher_authed:
        st.info("Sign in as Teacher to view `GET /api/automation/status/{request_id}`.")
    elif automation:
        for run in automation:
            with st.container(border=True):
                st.markdown(f"**Execution:** `{run.get('execution_id')}`")
                render_badge(run.get("status"))
                st.caption(
                    f"Recipient: `{run.get('recipient_email') or 'N/A'}` | "
                    f"Triggered: `{run.get('triggered_at') or '-'}`"
                )
                deliveries = run.get("email_deliveries") or []
                for delivery in deliveries:
                    st.write(
                        f"- Subject: *{delivery.get('subject')}* | "
                        f"Delivery: `{delivery.get('delivery_status')}` | "
                        f"Receipt: `{delivery.get('verification_status')}` | "
                        f"Message-ID: `{delivery.get('message_id') or '-'}`"
                    )
    else:
        st.caption("No n8n automation executions recorded for this request.")
