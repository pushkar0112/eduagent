"""Page 4: Quiz Generator & Structured Question Studio."""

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
    extract_a2a_details,
    inject_global_styles,
    render_badge,
    render_empty_state,
    render_mcq_card,
    render_page_header,
    render_quiz_review_summary,
    render_sidebar,
)

st.set_page_config(
    page_title="Quiz Generator — EduAgent", page_icon=":material/auto_awesome:", layout="wide"
)
inject_global_styles()
render_sidebar()

render_page_header(
    title="Quiz Generator",
    subtitle="Configure grounded MCQ and descriptive assessments with answer keys, explanations, and page citations.",
    breadcrumb="Assessments",
)

teacher_authed = get_role() == "Teacher" and is_teacher_authenticated()
public_client = get_api_client(allow_teacher_auth=False)
teacher_client = get_api_client(allow_teacher_auth=True)

col_config, col_canvas = st.columns([1.1, 2.2])

with col_config:
    with st.container(border=True):
        st.markdown("**Assessment Configuration**")
        if not teacher_authed:
            if get_role() == "Student":
                st.caption(
                    "New quiz generation is available to verified teachers. Students can load an existing Request ID below."
                )
            else:
                st.caption(
                    "Verify your Teacher API Key in the sidebar to generate a new quiz, or load an existing Request ID below."
                )

        docs: list[dict] = []
        if teacher_authed:
            try:
                docs = teacher_client.list_documents(limit=100).get("documents") or []
            except APIError as exc:
                st.warning(f"Could not fetch documents: {exc.message}")

        with st.form("quiz_generation_form"):
            doc_id = ""
            if docs:
                doc_options = {
                    f"{d.get('filename')} ({d.get('chapter') or '-'}) — {str(d.get('id'))[:8]}": str(
                        d.get("id")
                    )
                    for d in docs
                }
                doc_choice = st.selectbox("Textbook Document", options=list(doc_options.keys()))
                doc_id = doc_options[doc_choice]
            else:
                doc_id = st.text_input("Document ID (UUID)", placeholder="Paste Document ID")

            topic = st.text_input("Topic Focus", placeholder="e.g., Process Synchronization")
            difficulty = st.selectbox(
                "Difficulty Level", options=["Easy", "Medium", "Hard"], index=1
            )
            c1, c2 = st.columns(2)
            mcq_count = c1.number_input("MCQs", min_value=1, max_value=20, value=5)
            descriptive_count = c2.number_input("Descriptive", min_value=0, max_value=10, value=2)

            submitted = st.form_submit_button(
                "Generate Quiz",
                type="primary",
                width="stretch",
                disabled=not teacher_authed,
            )

        if submitted:
            if not doc_id.strip() or not topic.strip():
                st.error("Document ID and Topic Focus are required.")
            else:
                with st.spinner("Generating questions and verifying with A2A specialist..."):
                    try:
                        resp = teacher_client.run_generation(
                            document_id=doc_id.strip(),
                            chapter_topic=topic.strip(),
                            mcq_count=int(mcq_count),
                            descriptive_count=int(descriptive_count),
                            difficulty=difficulty,
                        )
                        rid = resp.get("request_id", "")
                        track_request(
                            request_id=rid,
                            chapter_topic=topic.strip(),
                            status=resp.get("status", ""),
                            document_id=doc_id.strip(),
                        )
                        st.session_state["qg_loaded_result"] = resp.get("result")
                        st.success(f"Quiz created (`{rid}`)")
                    except APIError as exc:
                        st.error(f"Quiz generation failed ({exc.status_code}): {exc.message}")
                    except Exception as exc:
                        st.error(f"Request error: {exc}")

    with st.container(border=True):
        st.markdown("**Load Existing Quiz**")
        tracked = get_tracked_requests()
        known_ids = [item["request_id"] for item in tracked if item.get("request_id")]
        selected_id = ""
        if known_ids:
            selected_id = st.selectbox(
                "Session Requests", options=[""] + known_ids, key="qg_known_select"
            )

        qp_rid = str(st.query_params.get("request_id") or "").strip()
        if qp_rid and st.session_state.get("qg_qp_loaded") != qp_rid:
            try:
                st.session_state["qg_loaded_result"] = public_client.get_generation_result(qp_rid)
                st.session_state["qg_qp_loaded"] = qp_rid
            except Exception:
                pass

        req_id_input = st.text_input(
            "Request ID",
            value=selected_id or qp_rid,
            placeholder="Paste Request ID UUID",
            key="qg_request_id_input",
        ).strip()

        if st.button("Load Quiz", width="stretch", key="qg_load_btn"):
            if not req_id_input:
                st.error("Please enter a Request ID.")
            else:
                try:
                    st.session_state["qg_loaded_result"] = public_client.get_generation_result(
                        req_id_input
                    )
                except APIError as exc:
                    st.error(f"Could not load quiz ({exc.status_code}): {exc.message}")
                except Exception as exc:
                    st.error(f"Backend error: {exc}")

with col_canvas:
    loaded = st.session_state.get("qg_loaded_result")
    if not loaded:
        render_empty_state(
            "Quiz Studio Canvas",
            "Configure parameters on the left to generate a new assessment, or load an existing Request ID.",
        )
    else:
        quiz = loaded.get("quiz_generation") or {}
        questions = quiz.get("questions") or []
        h_left, h_right = st.columns([3, 1])
        with h_left:
            st.subheader(
                quiz.get("quiz_title") or quiz.get("chapter_name") or "Generated Assessment"
            )
            st.caption(f"Request `{loaded.get('request_id')}` · {len(questions)} questions")
        with h_right:
            render_badge(loaded.get("status") or loaded.get("workflow_status"))

        t1, t2 = st.columns(2)
        show_answers = t1.toggle(
            "Reveal Answer Keys & Explanations", value=True, key="qg_show_answers"
        )
        show_citations = t2.toggle("Show Source Citations", value=True, key="qg_show_citations")

        if not questions:
            st.info("No questions present in this generation result.")
        else:
            for idx, q in enumerate(questions, start=1):
                render_mcq_card(q, idx, show_answers=show_answers, show_citations=show_citations)

        with st.container(border=True):
            st.markdown("**Accuracy & A2A Specialist Verification**")
            render_quiz_review_summary(
                loaded.get("accuracy_review"),
                a2a_override=extract_a2a_details(loaded),
            )
