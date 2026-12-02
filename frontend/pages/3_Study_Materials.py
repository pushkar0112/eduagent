"""Page 3: Study Materials — Preview, Generate, and Inspect Grounded Notes."""

from __future__ import annotations

import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

import streamlit as st

from frontend.api_client import APIError
from frontend.auth import (
    get_api_client,
    get_role,
    get_tracked_requests,
    is_teacher_authenticated,
    track_request,
)
from frontend.components import (
    inject_global_styles,
    render_badge,
    render_empty_state,
    render_evidence_passages,
    render_page_header,
    render_quiz_review_summary,
    render_sidebar,
    render_study_notes,
)

st.set_page_config(page_title="Study Materials — EduAgent", page_icon="📚", layout="wide")
inject_global_styles()
render_sidebar()

render_page_header(
    title="Study Materials",
    subtitle="Preview RAG retrieval, generate CrewAI study notes & quizzes (Teacher), or inspect any existing Request ID.",
    badge_status=get_role().lower(),
    badge_label=f"{get_role()} View",
)

teacher_authed = get_role() == "Teacher" and is_teacher_authenticated()
public_client = get_api_client(allow_teacher_auth=False)
teacher_client = get_api_client(allow_teacher_auth=True)

tab_inspect, tab_generate = st.tabs(
    ["Inspect Study Material by Request ID", "Generate / Preview from Document"]
)

with tab_inspect:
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
            "Select a known or session-tracked Request ID",
            options=[""] + known_ids,
            key="sm_known_request_select",
        )

    manual_request_id = st.text_input(
        "Or enter a Request ID (UUID)",
        value=selected_known,
        placeholder="e.g., 4cfb6cc7-c8bc-4265-a948-a074596dba94",
        key="sm_request_id_input",
    ).strip()

    if st.button("Load Study Material", type="primary", key="sm_load_btn"):
        if not manual_request_id:
            st.error("Enter a valid Request ID.")
        else:
            try:
                result = public_client.get_generation_result(manual_request_id)
                st.session_state["sm_loaded_result"] = result
            except APIError as exc:
                st.error(f"Failed to fetch generation result ({exc.status_code}): {exc.message}")
            except Exception as exc:
                st.error(f"Backend error: {exc}")

    loaded = st.session_state.get("sm_loaded_result")
    if loaded:
        st.divider()
        st.markdown(
            f"**Request ID:** `{loaded.get('request_id')}` | **Document:** {loaded.get('document_name') or loaded.get('document_id')}"
        )
        render_badge(loaded.get("status"))
        render_study_notes(loaded.get("study_notes"))
        st.divider()
        st.markdown("### Accuracy & A2A Verification Summary")
        render_quiz_review_summary(loaded.get("accuracy_review"))
    elif not known_ids:
        render_empty_state(
            "No Study Material Loaded",
            "Enter a Request ID above or generate a new study pack in the second tab.",
        )

with tab_generate:
    docs: list[dict] = []
    if teacher_authed:
        try:
            docs = teacher_client.list_documents(limit=100).get("documents") or []
        except APIError as exc:
            st.warning(f"Could not fetch document library: {exc.message}")

    selected_doc_id = ""
    if docs:
        doc_options = {
            f"{d.get('filename')} ({d.get('chapter') or 'No chapter'}) — {str(d.get('id'))[:8]}": str(
                d.get("id")
            )
            for d in docs
        }
        choice = st.selectbox(
            "Select Uploaded Document", options=list(doc_options.keys()), key="sm_doc_select"
        )
        selected_doc_id = doc_options[choice]
    else:
        selected_doc_id = st.text_input(
            "Document ID (UUID)",
            placeholder="Sign in as Teacher to browse uploaded documents, or paste a Document ID",
            key="sm_manual_doc_id",
        ).strip()

    col_topic, col_diff = st.columns([3, 1])
    with col_topic:
        chapter_topic = st.text_input(
            "Chapter or Topic",
            placeholder="e.g., Virtual Memory Paging and TLB",
            key="sm_chapter_topic",
        )
    with col_diff:
        difficulty = st.selectbox(
            "Difficulty", options=["Easy", "Medium", "Hard"], index=1, key="sm_difficulty"
        )

    col_prev, col_run = st.columns(2)
    with col_prev:
        preview_clicked = st.button(
            "Preview Retrieved Outline (RAG)", use_container_width=True, key="sm_preview_btn"
        )
    with col_run:
        run_clicked = st.button(
            "Run Multi-Agent Generation",
            type="primary",
            use_container_width=True,
            disabled=not teacher_authed,
            key="sm_run_btn",
        )
        if not teacher_authed:
            st.caption("Teacher authentication required for `POST /api/generation/run`.")

    if preview_clicked:
        if not selected_doc_id or not chapter_topic.strip():
            st.error("Both Document ID and Chapter/Topic are required.")
        else:
            try:
                preview = public_client.preview_generation(
                    document_id=selected_doc_id,
                    chapter_topic=chapter_topic.strip(),
                    difficulty=difficulty,
                )
                st.session_state["sm_preview_result"] = preview
            except APIError as exc:
                st.error(f"Preview failed ({exc.status_code}): {exc.message}")
            except Exception as exc:
                st.error(f"Preview request error: {exc}")

    if run_clicked:
        if not selected_doc_id or not chapter_topic.strip():
            st.error("Both Document ID and Chapter/Topic are required.")
        else:
            with st.spinner(
                "Running LangGraph + CrewAI + A2A workflow. This may take up to a minute..."
            ):
                try:
                    run_resp = teacher_client.run_generation(
                        document_id=selected_doc_id,
                        chapter_topic=chapter_topic.strip(),
                        difficulty=difficulty,
                    )
                    rid = run_resp.get("request_id", "")
                    track_request(
                        request_id=rid,
                        chapter_topic=chapter_topic.strip(),
                        status=run_resp.get("status", ""),
                        document_id=selected_doc_id,
                    )
                    st.session_state["sm_loaded_result"] = run_resp.get("result")
                    st.success(
                        f"Generation complete! Request ID: `{rid}` (Status: `{run_resp.get('status')}`)"
                    )
                except APIError as exc:
                    st.error(f"Generation failed ({exc.status_code}): {exc.message}")
                except Exception as exc:
                    st.error(f"Generation request error: {exc}")

    preview_result = st.session_state.get("sm_preview_result")
    if preview_result:
        st.divider()
        st.markdown("### Preview Result")
        render_badge(
            "ok" if preview_result.get("sufficient_evidence") else "warning",
            "Evidence Sufficient"
            if preview_result.get("sufficient_evidence")
            else "Limited Evidence",
        )
        render_study_notes(preview_result.get("study_notes"))
        with st.expander("Retrieved Source Passages", expanded=False):
            render_evidence_passages(preview_result.get("retrieved_passages"))
