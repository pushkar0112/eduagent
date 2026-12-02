"""Reusable renderers for study notes, quiz questions, and accuracy reviews."""

from __future__ import annotations

import html
from typing import Any

import streamlit as st

from frontend.components.citations import render_citations_list
from frontend.components.status_badges import render_badge


def render_study_notes(study_notes: dict[str, Any] | None) -> None:
    """Render structured StudyNotes payload from backend."""
    if not study_notes:
        st.info("No study notes present in this generation payload.")
        return

    chapter = study_notes.get("chapter_name") or "Study Notes"
    difficulty = study_notes.get("difficulty_level") or "Standard"
    st.subheader(chapter)
    render_badge("info", f"Difficulty: {difficulty}")

    summary = study_notes.get("summary")
    if summary:
        st.markdown("#### Summary")
        st.write(summary)

    objectives = study_notes.get("learning_objectives") or []
    if objectives:
        st.markdown("#### Learning Objectives")
        for obj in objectives:
            text = obj.get("objective", "")
            cites = obj.get("citations") or []
            pages = ", ".join(
                f"p.{c.get('page_number')}" for c in cites if c.get("page_number") is not None
            )
            suffix = f" *({pages})*" if pages else ""
            st.markdown(f"- {text}{suffix}")

    topics = study_notes.get("topic_explanations") or []
    if topics:
        st.markdown("#### Topic Explanations")
        for idx, topic in enumerate(topics, start=1):
            title = topic.get("topic_title") or f"Topic {idx}"
            with st.expander(title, expanded=(idx == 1)):
                st.write(topic.get("explanation", ""))
                key_points = topic.get("key_points") or []
                if key_points:
                    st.markdown("**Key Points**")
                    for kp in key_points:
                        st.markdown(f"- {kp}")
                render_citations_list(topic.get("citations"), title="Topic Citations")

    key_terms = study_notes.get("key_terms") or []
    if key_terms:
        st.markdown("#### Key Terms")
        st.write(", ".join(f"`{term}`" for term in key_terms))

    unsupported = study_notes.get("unsupported_topics") or []
    if unsupported:
        st.warning("Topics not supported by uploaded textbook evidence: " + ", ".join(unsupported))

    render_citations_list(
        study_notes.get("citations"),
        title="Overall Study Notes Citations",
    )


def render_mcq_card(
    question: dict[str, Any],
    index: int,
    *,
    show_answers: bool = False,
    show_citations: bool = True,
) -> None:
    """Render a single QuizQuestion (MCQ or descriptive) in inspection mode."""
    q_type = (question.get("question_type") or "mcq").upper()
    diff = question.get("difficulty") or "Medium"
    q_text = question.get("question_text") or ""

    st.markdown(
        f"""
        <div class="edu-question-card">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:0.4rem;">
            <span style="font-weight:700;color:#4F46E5;">Question {index} ({html.escape(q_type)})</span>
            <span style="font-size:0.78rem;color:#64748B;">Difficulty: {html.escape(str(diff))}</span>
          </div>
          <div style="font-size:0.98rem;font-weight:500;color:#0F172A;">{html.escape(q_text)}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    options = question.get("options") or []
    if options:
        for opt in options:
            label = opt.get("label", "")
            text = opt.get("text", "")
            is_correct = label == question.get("correct_answer")
            prefix = "✓ " if (show_answers and is_correct) else ""
            st.markdown(f"- **{prefix}{label}.** {text}")

    if show_answers:
        st.success(f"**Correct / Model Answer:** {question.get('correct_answer', '')}")
        explanation = question.get("explanation")
        if explanation:
            st.info(f"**Explanation:** {explanation}")

    if show_citations:
        render_citations_list(question.get("citations"), title="Question Citations")


def render_quiz_review_summary(accuracy_review: dict[str, Any] | None) -> None:
    """Render AccuracyReview and A2A specialist verification details."""
    if not accuracy_review:
        st.caption("No accuracy review record attached.")
        return

    verdict = accuracy_review.get("overall_verdict") or "UNKNOWN"
    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.markdown("**Overall Verdict**")
        render_badge(verdict)
    with col2:
        st.metric(
            "Grounded Citations", "Yes" if accuracy_review.get("citations_grounded") else "No"
        )
    with col3:
        st.metric("Unsupported Claims", len(accuracy_review.get("unsupported_claims") or []))
    with col4:
        a2a = accuracy_review.get("specialist_verification") or {}
        st.metric("A2A Specialist", a2a.get("status", "N/A"))

    summary = accuracy_review.get("summary")
    if summary:
        st.write(summary)

    a2a = accuracy_review.get("specialist_verification")
    if a2a:
        with st.expander("A2A External Specialist Verification Details", expanded=False):
            c1, c2, c3 = st.columns(3)
            c1.write(f"**Specialist:** {a2a.get('specialist_name', 'Unknown')}")
            c2.write(f"**Verdict:** {a2a.get('verdict', 'Unknown')}")
            conf = a2a.get("confidence_score")
            c3.write(f"**Confidence:** {f'{float(conf):.2f}' if conf is not None else 'N/A'}")

            if a2a.get("conflict_detected"):
                st.warning(
                    f"Conflict detected with local reviewer: {a2a.get('conflict_reason') or 'See comments'}"
                )
            if a2a.get("task_id"):
                st.caption(f"A2A Task ID: `{a2a.get('task_id')}`")
            if a2a.get("comments"):
                st.write(a2a.get("comments"))
