"""Page 6: Human-in-the-Loop Teacher Approval Review Workspace."""

from __future__ import annotations

import contextlib
import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

import streamlit as st

from frontend.api_client import APIError
from frontend.auth import get_api_client
from frontend.components import (
    inject_global_styles,
    render_auth_banner,
    render_citations_list,
    render_empty_state,
    render_mcq_card,
    render_page_header,
    render_quiz_review_summary,
    render_sidebar,
    render_stat_row,
    render_study_notes,
)

st.set_page_config(
    page_title="Teacher Approvals — EduAgent", page_icon=":material/verified:", layout="wide"
)
inject_global_styles()
render_sidebar()

render_page_header(
    title="Teacher Approval Queue",
    subtitle="Audit AI-generated notes, quiz items, citations, and A2A specialist verdicts before releasing course materials.",
    breadcrumb="Teacher Studio",
)

if not render_auth_banner(require_teacher=True):
    st.stop()

client = get_api_client(allow_teacher_auth=True)

try:
    pending = client.list_pending_approvals()
except APIError as exc:
    st.error(f"Could not fetch pending approvals ({exc.status_code}): {exc.message}")
    st.stop()
except Exception as exc:
    st.error(f"Backend connection error: {exc}")
    st.stop()

if not pending:
    render_empty_state(
        "Approval Queue Empty",
        "No requests are waiting at the LangGraph human_approval interrupt.",
    )
    st.stop()

options = {
    f"{item.get('chapter_name', 'Untitled')} · {str(item.get('request_id'))[:8]} (Rev {item.get('revision_count', 0)})": item[
        "request_id"
    ]
    for item in pending
}
selected_label = st.selectbox(
    f"Pending Approval Queue ({len(pending)} awaiting decision)",
    options=list(options.keys()),
    key="ta_pending_select",
)
approval_id = options[selected_label]

try:
    details = client.get_approval_details(approval_id)
except APIError as exc:
    st.error(f"Could not load approval details ({exc.status_code}): {exc.message}")
    st.stop()

history: list[dict] = []
automation_runs: list[dict] = []
with contextlib.suppress(Exception):
    history = client.get_approval_history(approval_id)
with contextlib.suppress(Exception):
    automation_runs = client.get_automation_status(approval_id)


@st.dialog("Confirm Teacher Decision")
def _confirm_decision_dialog(target_id: str, decision: str, comments: str) -> None:
    st.write(f"Submit **{decision}** for Request ID `{target_id}`?")
    if decision == "APPROVE":
        st.warning(
            "Approving resumes LangGraph to COMPLETED and may trigger configured n8n email delivery."
        )
    else:
        st.info(f"Teacher feedback: {comments}")

    c1, c2 = st.columns(2)
    if c1.button("Confirm & Submit", type="primary", width="stretch"):
        st.session_state["ta_submitting"] = True
        try:
            res = client.submit_approval_decision(
                approval_id=target_id,
                decision=decision,
                comments=comments.strip() or None,
            )
            st.session_state["ta_last_decision_msg"] = (
                f"Submitted `{res.get('decision')}` for `{res.get('request_id')}` -> "
                f"Workflow status: `{res.get('workflow_status')}`"
            )
        except APIError as exc:
            st.session_state["ta_last_decision_err"] = (
                f"Decision failed ({exc.status_code}): {exc.message}"
            )
        finally:
            st.session_state["ta_submitting"] = False
            st.rerun()
    if c2.button("Cancel", width="stretch"):
        st.rerun()


if st.session_state.get("ta_last_decision_msg"):
    st.success(st.session_state.pop("ta_last_decision_msg"))
if st.session_state.get("ta_last_decision_err"):
    st.error(st.session_state.pop("ta_last_decision_err"))

render_stat_row(
    [
        (
            "Source Document",
            details.get("document_name") or "Unknown",
            f"ID: {str(approval_id)[:12]}",
            "documents",
        ),
        (
            "Revision Cycle",
            f"{details.get('revision_count', 0)} / {details.get('maximum_revisions', 2)}",
            "Bounded self-correction count",
            "activity",
        ),
        (
            "Local Reviewer",
            details.get("reviewer_verdict") or "N/A",
            "Accuracy Reviewer verdict",
            "shield",
        ),
        (
            "Workflow Gate",
            str(details.get("workflow_status") or "pending").replace("_", " ").title(),
            "LangGraph state",
            "approval",
        ),
    ]
)

acc = details.get("accuracy_review") or {}
a2a = acc.get("specialist_verification") or {}
if a2a.get("conflict_detected"):
    st.warning(
        f"**A2A Specialist Conflict Detected:** {a2a.get('conflict_reason') or 'Local reviewer and external specialist disagreed; verify evidence carefully.'}"
    )

st.markdown('<div style="height:0.35rem;"></div>', unsafe_allow_html=True)

tab_notes, tab_quiz, tab_citations, tab_history = st.tabs(
    [
        "Study Material",
        "Quiz Preview",
        "Citations & A2A Verification",
        "Revision History & Automation",
    ]
)

with tab_notes:
    render_study_notes(details.get("study_notes"))

with tab_quiz:
    quiz = details.get("quiz_generation") or {}
    questions = quiz.get("questions") or []
    if not questions:
        st.info("No quiz questions attached to this approval request.")
    else:
        for i, q in enumerate(questions, start=1):
            render_mcq_card(q, i, show_answers=True, show_citations=True)

with tab_citations:
    render_quiz_review_summary(acc)
    notes = details.get("study_notes") or {}
    render_citations_list(notes.get("citations"), title="Chapter Source Citations")
    errors = details.get("errors") or []
    if errors:
        st.error("Workflow Errors Recorded:")
        for err in errors:
            st.markdown(f"- {err}")

with tab_history:
    st.markdown("**Teacher Revision & Decision History**")
    if history:
        st.dataframe(history, width="stretch", hide_index=True)
    else:
        st.caption("No prior teacher decisions recorded for this request.")

    st.markdown("**n8n Automation & Delivery Records**")
    if automation_runs:
        st.dataframe(automation_runs, width="stretch", hide_index=True)
    else:
        st.caption("No delivery runs executed for this request.")

with st.container(border=True):
    st.markdown("**Teacher Decision Dock**")
    teacher_comments = st.text_area(
        "Review Comments",
        placeholder="Optional for Approve · Required for Request Revision or Reject.",
        key="ta_comments_input",
    )

    submitting = bool(st.session_state.get("ta_submitting", False))
    b1, b2, b3 = st.columns(3)

    if b1.button(
        "Approve", type="primary", width="stretch", disabled=submitting, key="ta_approve_btn"
    ):
        _confirm_decision_dialog(approval_id, "APPROVE", teacher_comments)

    if b2.button("Request Revision", width="stretch", disabled=submitting, key="ta_revise_btn"):
        if not teacher_comments.strip():
            st.error("Comments are required when requesting a revision.")
        else:
            _confirm_decision_dialog(approval_id, "REQUEST_REVISION", teacher_comments)

    if b3.button("Reject", width="stretch", disabled=submitting, key="ta_reject_btn"):
        if not teacher_comments.strip():
            st.error("Comments are required when rejecting generated content.")
        else:
            _confirm_decision_dialog(approval_id, "REJECT", teacher_comments)
