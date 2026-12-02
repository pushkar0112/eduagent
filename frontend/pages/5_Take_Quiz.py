"""Page 5: Interactive Exam-Like Quiz Runner."""

from __future__ import annotations

import contextlib
import html
import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

import streamlit as st

from frontend.api_client import APIError
from frontend.auth import get_api_client, get_tracked_requests
from frontend.components import (
    inject_global_styles,
    render_badge,
    render_citations_list,
    render_empty_state,
    render_page_header,
    render_sidebar,
)

st.set_page_config(page_title="Take Quiz — EduAgent", page_icon=":material/quiz:", layout="wide")
inject_global_styles()
render_sidebar()

render_page_header(
    title="Interactive Quiz",
    subtitle="Distraction-free exam workspace with progress tracking and cited answer explanations.",
    breadcrumb="Assessments",
)

client = get_api_client(allow_teacher_auth=False)

qp_rid = str(st.query_params.get("request_id") or "").strip()
if qp_rid and st.session_state.get("tq_qp_loaded") != qp_rid:
    with contextlib.suppress(Exception):
        st.session_state["tq_quiz_payload"] = client.get_generation_result(qp_rid)
        st.session_state["tq_idx"] = 0
        st.session_state["tq_answers"] = {}
        st.session_state["tq_submitted"] = False
        st.session_state["tq_qp_loaded"] = qp_rid

with st.container(border=True):
    c_sel, c_in, c_btn = st.columns([2, 3, 1])
    tracked = get_tracked_requests()
    known_ids = [item["request_id"] for item in tracked if item.get("request_id")]
    selected_known = ""
    with c_sel:
        if known_ids:
            selected_known = st.selectbox(
                "Session Quizzes", options=[""] + known_ids, key="tq_known_select"
            )
        else:
            st.caption("Quiz Source")
            st.write("Load via Request ID")
    with c_in:
        req_id = st.text_input(
            "Quiz Request ID",
            value=selected_known or qp_rid,
            placeholder="Paste a generated Request ID UUID",
            key="tq_request_id_input",
        ).strip()
    with c_btn:
        st.write("")
        st.write("")
        load_clicked = st.button("Load Quiz", type="primary", width="stretch", key="tq_load_btn")

if load_clicked:
    if not req_id:
        st.error("Enter a Request ID to load a quiz.")
    else:
        try:
            payload = client.get_generation_result(req_id)
            st.session_state["tq_quiz_payload"] = payload
            st.session_state["tq_idx"] = 0
            st.session_state["tq_answers"] = {}
            st.session_state["tq_submitted"] = False
        except APIError as exc:
            st.error(f"Could not load quiz ({exc.status_code}): {exc.message}")
        except Exception as exc:
            st.error(f"Backend error: {exc}")

payload = st.session_state.get("tq_quiz_payload")
if not payload:
    render_empty_state(
        "No Active Quiz Session",
        "Enter a Request ID above to load questions from `GET /api/generation/{request_id}/result`.",
    )
    st.stop()

quiz = payload.get("quiz_generation") or {}
questions = quiz.get("questions") or []
if not questions:
    render_empty_state("No Questions Available", "This generation result contains 0 questions.")
    st.stop()


@st.dialog("Submit Quiz Attempt?")
def _confirm_submit_dialog(answered_count: int, total_count: int) -> None:
    st.write(f"You answered **{answered_count} of {total_count}** questions.")
    st.caption(
        "Note: No backend quiz-submission endpoint exists yet; results are graded locally against "
        "backend answer keys and are not persisted to the database."
    )
    if answered_count < total_count:
        st.warning("Unanswered MCQs are scored as incorrect.")
    c1, c2 = st.columns(2)
    if c1.button("Confirm Submit", type="primary", width="stretch"):
        st.session_state["tq_submitted"] = True
        st.rerun()
    if c2.button("Continue Quiz", width="stretch"):
        st.rerun()


total = len(questions)
answers: dict[str, str] = st.session_state.setdefault("tq_answers", {})

if not st.session_state.get("tq_submitted", False):
    idx = max(0, min(int(st.session_state.get("tq_idx", 0)), total - 1))
    st.session_state["tq_idx"] = idx

    # Progress & Stepper Header
    st.progress(
        (idx + 1) / total,
        text=f"Question {idx + 1} of {total} · {quiz.get('chapter_name', 'Assessment')} · Answered {len(answers)}/{total}",
    )

    dots_html: list[str] = []
    for i, item in enumerate(questions):
        item_id = str(item.get("question_id") or f"q_{i}")
        is_current = i == idx
        is_answered = item_id in answers
        if is_current:
            style = "background:#4F46E5;color:#FFFFFF;border-color:#4F46E5;"
        elif is_answered:
            style = "background:#EEF2FF;color:#4338CA;border-color:#C7D2FE;"
        else:
            style = "background:#FFFFFF;color:#64748B;border-color:#E2E8F0;"
        dots_html.append(
            f'<span style="display:inline-flex;align-items:center;justify-content:center;width:26px;height:26px;'
            f'border-radius:7px;border:1px solid;font-size:0.76rem;font-weight:600;margin-right:0.3rem;{style}">'
            f"{i + 1}</span>"
        )
    st.markdown(
        f'<div style="margin:0.3rem 0 0.75rem 0;">{"".join(dots_html)}</div>',
        unsafe_allow_html=True,
    )

    q = questions[idx]
    q_id = str(q.get("question_id") or f"q_{idx}")
    q_type = (q.get("question_type") or "mcq").lower()

    with st.container(border=True):
        c_stem_l, c_stem_r = st.columns([4, 1])
        with c_stem_l:
            st.markdown(
                f'<div class="edu-q-num">Question {idx + 1} of {total}</div>',
                unsafe_allow_html=True,
            )
            st.markdown(f"#### {html.escape(str(q.get('question_text', '')))}")
        with c_stem_r:
            render_badge("info", f"{q_type.upper()} · {q.get('difficulty', 'Medium')}")

        options = q.get("options") or []
        if options and q_type == "mcq":
            option_labels = [
                str(opt.get("identifier") or opt.get("label") or "") for opt in options
            ]
            option_map = {
                str(
                    opt.get("identifier") or opt.get("label") or ""
                ): f"{opt.get('identifier') or opt.get('label')}. {opt.get('text')}"
                for opt in options
            }
            existing_choice = answers.get(q_id)
            default_index = (
                option_labels.index(existing_choice) if existing_choice in option_labels else None
            )
            choice = st.radio(
                "Choose one answer:",
                options=option_labels,
                format_func=lambda lbl: option_map.get(lbl, lbl),
                index=default_index,
                key=f"tq_radio_{q_id}_{idx}",
            )
            if choice is not None:
                answers[q_id] = choice
        else:
            response_text = st.text_area(
                "Your Answer",
                value=answers.get(q_id, ""),
                height=160,
                placeholder="Write a clear explanation grounded in the chapter...",
                key=f"tq_text_{q_id}_{idx}",
            )
            if response_text.strip():
                answers[q_id] = response_text.strip()
            elif q_id in answers:
                del answers[q_id]

    nav1, nav2, nav_spacer, nav3 = st.columns([1, 1, 1.5, 1.5])
    if nav1.button("Previous", disabled=(idx == 0), width="stretch", key="tq_prev_btn"):
        st.session_state["tq_idx"] = max(0, idx - 1)
        st.rerun()
    if nav2.button("Next", disabled=(idx >= total - 1), width="stretch", key="tq_next_btn"):
        st.session_state["tq_idx"] = min(total - 1, idx + 1)
        st.rerun()
    if nav3.button("Submit Quiz", type="primary", width="stretch", key="tq_finish_btn"):
        _confirm_submit_dialog(len(answers), total)
else:
    mcq_questions = [q for q in questions if (q.get("question_type") or "mcq").lower() == "mcq"]
    mcq_correct = sum(
        1
        for q in mcq_questions
        if answers.get(str(q.get("question_id") or f"q_{questions.index(q)}"))
        == q.get("correct_answer")
    )

    st.subheader(f"Results — {quiz.get('chapter_name', 'Assessment')}")
    st.caption(
        "Client-side evaluation against backend-verified answer keys (`GET /api/generation/{id}/result`); "
        "no submission endpoint exists on the backend so this attempt is not stored."
    )

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("MCQ Score", f"{mcq_correct} / {len(mcq_questions)}" if mcq_questions else "N/A")
    m2.metric("Descriptive Items", len(questions) - len(mcq_questions))
    m3.metric("Attempted", f"{len(answers)} / {total}")
    with m4:
        st.write("")
        if st.button("Retake Quiz", width="stretch", key="tq_reset_btn"):
            st.session_state["tq_idx"] = 0
            st.session_state["tq_answers"] = {}
            st.session_state["tq_submitted"] = False
            st.rerun()

    for i, q in enumerate(questions):
        q_id = str(q.get("question_id") or f"q_{i}")
        user_ans = answers.get(q_id, "(Not answered)")
        correct_ans = q.get("correct_answer", "")
        q_type = (q.get("question_type") or "mcq").lower()

        with st.container(border=True):
            st.markdown(f"**Q{i + 1}. {q.get('question_text', '')}**")
            if q_type == "mcq":
                if user_ans == correct_ans:
                    st.success(f"Correct — Your answer: `{user_ans}`")
                else:
                    st.error(f"Incorrect — Your answer: `{user_ans}` · Expected: `{correct_ans}`")
            else:
                st.write(f"**Your Response:** {user_ans}")
                st.info(f"**Backend Model Answer:** {correct_ans}")

            if q.get("explanation"):
                st.caption(f"Explanation: {q.get('explanation')}")
            render_citations_list(q.get("citations"), title="Citations")
