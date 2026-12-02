"""Page 5: Interactive Student Quiz Runner."""

from __future__ import annotations

import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

import streamlit as st

from frontend.api_client import APIError
from frontend.auth import get_api_client, get_role, get_tracked_requests
from frontend.components import (
    inject_global_styles,
    render_badge,
    render_citations_list,
    render_empty_state,
    render_page_header,
    render_sidebar,
)

st.set_page_config(page_title="Take Quiz — EduAgent", page_icon="✍️", layout="wide")
inject_global_styles()
render_sidebar()

render_page_header(
    title="Take Interactive Quiz",
    subtitle="Attempt generated MCQ and descriptive questions one question at a time with cited explanations.",
    badge_status=get_role().lower(),
    badge_label=f"{get_role()} Mode",
)

st.info(
    "**Evaluation Scope Notice:** The backend currently serves generated questions and answer keys via "
    "`GET /api/generation/{request_id}/result` without a persisted `POST /api/quiz/submit` grading endpoint. "
    "MCQ answers are checked locally against backend-verified keys, and descriptive answers display the backend model answer."
)

client = get_api_client(allow_teacher_auth=False)

tracked = get_tracked_requests()
known_ids = [item["request_id"] for item in tracked if item.get("request_id")]
selected_known = ""
if known_ids:
    selected_known = st.selectbox(
        "Choose a Request ID from this session",
        options=[""] + known_ids,
        key="tq_known_select",
    )

col_in, col_btn = st.columns([4, 1])
with col_in:
    req_id = st.text_input(
        "Quiz Request ID",
        value=selected_known,
        placeholder="Enter a generated Request ID UUID",
        key="tq_request_id_input",
    ).strip()
with col_btn:
    st.write("")
    st.write("")
    load_clicked = st.button(
        "Start / Load Quiz", type="primary", use_container_width=True, key="tq_load_btn"
    )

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
        "Ready When You Are",
        "Load a generated quiz by Request ID above to start answering questions.",
    )
    st.stop()

quiz = payload.get("quiz_generation") or {}
questions = quiz.get("questions") or []
if not questions:
    render_empty_state("No Questions Available", "This generation result contains 0 questions.")
    st.stop()


@st.dialog("Submit Quiz Attempt?")
def _confirm_submit_dialog(answered_count: int, total_count: int) -> None:
    st.write(f"You have answered **{answered_count} of {total_count}** questions.")
    if answered_count < total_count:
        st.warning("Some questions are unanswered. Unanswered MCQs will be scored as incorrect.")
    c1, c2 = st.columns(2)
    if c1.button("Confirm Submit", type="primary", use_container_width=True):
        st.session_state["tq_submitted"] = True
        st.rerun()
    if c2.button("Keep Reviewing", use_container_width=True):
        st.rerun()


total = len(questions)
answers: dict[str, str] = st.session_state.setdefault("tq_answers", {})

if not st.session_state.get("tq_submitted", False):
    idx = max(0, min(int(st.session_state.get("tq_idx", 0)), total - 1))
    st.session_state["tq_idx"] = idx

    st.progress(
        (idx + 1) / total,
        text=f"Question {idx + 1} of {total} — {quiz.get('chapter_name', 'Quiz')}",
    )

    q = questions[idx]
    q_id = str(q.get("question_id") or f"q_{idx}")
    q_type = (q.get("question_type") or "mcq").lower()

    st.markdown(f"### Q{idx + 1}. {q.get('question_text', '')}")
    render_badge("info", f"{q_type.upper()} | {q.get('difficulty', 'Medium')}")

    options = q.get("options") or []
    if options and q_type == "mcq":
        option_labels = [opt.get("label", "") for opt in options]
        option_map = {
            opt.get("label", ""): f"{opt.get('label')}. {opt.get('text')}" for opt in options
        }
        existing_choice = answers.get(q_id)
        default_index = (
            option_labels.index(existing_choice) if existing_choice in option_labels else None
        )
        choice = st.radio(
            "Select an option:",
            options=option_labels,
            format_func=lambda lbl: option_map.get(lbl, lbl),
            index=default_index,
            key=f"tq_radio_{q_id}_{idx}",
        )
        if choice is not None:
            answers[q_id] = choice
    else:
        response_text = st.text_area(
            "Your Written Response",
            value=answers.get(q_id, ""),
            height=150,
            key=f"tq_text_{q_id}_{idx}",
        )
        if response_text.strip():
            answers[q_id] = response_text.strip()
        elif q_id in answers:
            del answers[q_id]

    nav1, nav2, nav3 = st.columns([1, 1, 2])
    if nav1.button("Previous", disabled=(idx == 0), use_container_width=True, key="tq_prev_btn"):
        st.session_state["tq_idx"] = max(0, idx - 1)
        st.rerun()
    if nav2.button(
        "Next", disabled=(idx >= total - 1), use_container_width=True, key="tq_next_btn"
    ):
        st.session_state["tq_idx"] = min(total - 1, idx + 1)
        st.rerun()
    if nav3.button(
        "Finish & Check Answers", type="primary", use_container_width=True, key="tq_finish_btn"
    ):
        _confirm_submit_dialog(len(answers), total)
else:
    st.subheader(f"Quiz Results — {quiz.get('chapter_name', 'Generated Quiz')}")
    mcq_questions = [q for q in questions if (q.get("question_type") or "mcq").lower() == "mcq"]
    mcq_correct = sum(
        1
        for i, q in enumerate(mcq_questions)
        if answers.get(str(q.get("question_id") or f"q_{questions.index(q)}"))
        == q.get("correct_answer")
    )

    m1, m2, m3 = st.columns(3)
    m1.metric("MCQ Score", f"{mcq_correct} / {len(mcq_questions)}" if mcq_questions else "N/A")
    m2.metric("Descriptive Questions", len(questions) - len(mcq_questions))
    m3.metric("Total Questions Attempted", f"{len(answers)} / {total}")

    if st.button("Reset & Retake Quiz", key="tq_reset_btn"):
        st.session_state["tq_idx"] = 0
        st.session_state["tq_answers"] = {}
        st.session_state["tq_submitted"] = False
        st.rerun()

    st.divider()
    for i, q in enumerate(questions):
        q_id = str(q.get("question_id") or f"q_{i}")
        user_ans = answers.get(q_id, "(No answer)")
        correct_ans = q.get("correct_answer", "")
        q_type = (q.get("question_type") or "mcq").lower()

        with st.container(border=True):
            st.markdown(f"**Q{i + 1}. {q.get('question_text', '')}**")
            if q_type == "mcq":
                if user_ans == correct_ans:
                    st.success(f"Correct — Your answer: `{user_ans}`")
                else:
                    st.error(
                        f"Incorrect — Your answer: `{user_ans}` | Correct answer: `{correct_ans}`"
                    )
            else:
                st.write(f"**Your Response:** {user_ans}")
                st.info(f"**Model Answer:** {correct_ans}")

            if q.get("explanation"):
                st.caption(f"Explanation: {q.get('explanation')}")
            render_citations_list(q.get("citations"), title="Reference Citations")
