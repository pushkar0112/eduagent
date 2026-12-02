"""Page 4: Quiz Generator & Question Review."""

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
    render_mcq_card,
    render_page_header,
    render_quiz_review_summary,
    render_sidebar,
)

st.set_page_config(page_title="Quiz Generator — EduAgent", page_icon="📝", layout="wide")
inject_global_styles()
render_sidebar()

render_page_header(
    title="Quiz Generator",
    subtitle="Generate grounded MCQ and descriptive questions with page-level citations and A2A specialist verification.",
    badge_status=get_role().lower(),
    badge_label=f"{get_role()} View",
)

teacher_authed = get_role() == "Teacher" and is_teacher_authenticated()
public_client = get_api_client(allow_teacher_auth=False)
teacher_client = get_api_client(allow_teacher_auth=True)

with st.expander("Generate New Quiz Pack (POST /api/generation/run)", expanded=teacher_authed):
    if not teacher_authed:
        st.info(
            "Generating a new persisted quiz run requires **Teacher** authentication. "
            "Sign in via the sidebar, or inspect an existing Request ID below."
        )
    else:
        docs: list[dict] = []
        try:
            docs = teacher_client.list_documents(limit=100).get("documents") or []
        except APIError as exc:
            st.warning(f"Could not fetch documents: {exc.message}")

        with st.form("quiz_generation_form"):
            doc_id = ""
            if docs:
                doc_options = {
                    f"{d.get('filename')} ({d.get('chapter') or 'No chapter'}) — {str(d.get('id'))[:8]}": str(
                        d.get("id")
                    )
                    for d in docs
                }
                doc_choice = st.selectbox("Textbook Document", options=list(doc_options.keys()))
                doc_id = doc_options[doc_choice]
            else:
                doc_id = st.text_input("Document ID (UUID)")

            topic = st.text_input(
                "Chapter / Topic Focus", placeholder="e.g., Process Synchronization"
            )
            c1, c2, c3 = st.columns(3)
            mcq_count = c1.number_input("MCQ Count", min_value=1, max_value=20, value=3)
            descriptive_count = c2.number_input(
                "Descriptive Count", min_value=0, max_value=10, value=2
            )
            difficulty = c3.selectbox("Difficulty", options=["Easy", "Medium", "Hard"], index=1)

            submitted = st.form_submit_button("Generate Quiz Pack", type="primary")

        if submitted:
            if not doc_id.strip() or not topic.strip():
                st.error("Document ID and Chapter / Topic Focus are required.")
            else:
                with st.spinner(
                    "Generating quiz questions and running A2A specialist verification..."
                ):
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
                        st.success(f"Quiz generated! Request ID: `{rid}`")
                    except APIError as exc:
                        st.error(f"Quiz generation failed ({exc.status_code}): {exc.message}")
                    except Exception as exc:
                        st.error(f"Request error: {exc}")

st.markdown("### Inspect Generated Quiz by Request ID")
tracked = get_tracked_requests()
known_ids = [item["request_id"] for item in tracked if item.get("request_id")]
selected_id = ""
if known_ids:
    selected_id = st.selectbox(
        "Session Request IDs", options=[""] + known_ids, key="qg_known_select"
    )

req_id_input = st.text_input(
    "Request ID",
    value=selected_id,
    placeholder="Paste any Request ID UUID",
    key="qg_request_id_input",
).strip()

if st.button("Load Quiz", key="qg_load_btn"):
    if not req_id_input:
        st.error("Please enter a Request ID.")
    else:
        try:
            st.session_state["qg_loaded_result"] = public_client.get_generation_result(req_id_input)
        except APIError as exc:
            st.error(f"Could not load quiz ({exc.status_code}): {exc.message}")
        except Exception as exc:
            st.error(f"Backend error: {exc}")

loaded = st.session_state.get("qg_loaded_result")
if not loaded:
    render_empty_state(
        "No Quiz Loaded",
        "Generate a new quiz pack above or load an existing Request ID.",
    )
else:
    quiz = loaded.get("quiz_generation") or {}
    questions = quiz.get("questions") or []
    st.divider()
    col_a, col_b = st.columns([3, 1])
    with col_a:
        st.subheader(quiz.get("chapter_name") or "Generated Quiz")
        st.caption(f"Request ID: `{loaded.get('request_id')}` | Total Questions: {len(questions)}")
    with col_b:
        render_badge(loaded.get("status"))

    t1, t2 = st.columns(2)
    show_answers = t1.toggle("Show Answer Keys & Explanations", value=True, key="qg_show_answers")
    show_citations = t2.toggle("Show Page-Level Citations", value=True, key="qg_show_citations")

    if not questions:
        st.info("No questions present in this generation result.")
    else:
        for idx, q in enumerate(questions, start=1):
            render_mcq_card(q, idx, show_answers=show_answers, show_citations=show_citations)

    st.divider()
    st.markdown("### Verification & Accuracy Review")
    render_quiz_review_summary(loaded.get("accuracy_review"))
