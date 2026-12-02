"""Reading workspace renderers for study notes, structured quizzes, and verification."""

from __future__ import annotations

import html
from typing import Any

import streamlit as st

from frontend.components.citations import render_citations_list
from frontend.components.status_badges import render_badge


def extract_a2a_details(payload: dict[str, Any] | None) -> dict[str, Any]:
    """Extract A2A specialist verification details from either accuracy_review or execution_history."""
    if not payload:
        return {}
    acc = payload.get("accuracy_review") or {}
    if isinstance(acc.get("specialist_verification"), dict):
        return acc["specialist_verification"]

    for entry in payload.get("execution_history") or []:
        if not isinstance(entry, dict):
            continue
        name = str(entry.get("agent_name") or "").lower()
        task = str(entry.get("task_name") or "").lower()
        if "specialist" in name or "a2a" in name or task == "specialist_verification":
            out = entry.get("output_json") or {}
            results = out.get("results") or []
            first_res = results[0] if results and isinstance(results[0], dict) else {}
            return {
                "specialist_name": out.get("specialist_name")
                or entry.get("agent_name")
                or "A2A Specialist",
                "verdict": out.get("overall_verdict") or first_res.get("verdict") or "SUPPORTED",
                "status": entry.get("status") or "completed",
                "confidence_score": first_res.get("confidence_score"),
                "conflict_detected": bool(
                    first_res.get("conflict_detected") or out.get("requires_escalation")
                ),
                "comments": out.get("summary") or entry.get("output_summary"),
                "task_id": entry.get("task_name"),
            }
    return {}


def render_study_notes(study_notes: dict[str, Any] | None) -> None:
    """Render StudyNotes across both live and schema-normalized payload formats."""
    if not study_notes:
        st.info("No study notes present in this generation payload.")
        return

    chapter = study_notes.get("chapter_name") or study_notes.get("chapter_title") or "Study Notes"
    difficulty = study_notes.get("difficulty_level") or "Medium"

    st.subheader(chapter)
    render_badge("info", f"Difficulty: {difficulty}")

    summary = study_notes.get("summary") or study_notes.get("chapter_summary")
    if summary:
        st.markdown(
            '<div class="edu-section-label">Executive Summary</div>', unsafe_allow_html=True
        )
        st.markdown(
            f'<div class="edu-callout">{html.escape(str(summary))}</div>', unsafe_allow_html=True
        )

    key_terms = study_notes.get("key_terms") or []
    if not key_terms and isinstance(study_notes.get("important_definitions"), dict):
        key_terms = list(study_notes["important_definitions"].keys())
    if key_terms:
        st.markdown(
            '<div class="edu-section-label">Important Concepts &amp; Terms</div>',
            unsafe_allow_html=True,
        )
        chips_html = "".join(
            f'<span class="edu-chip">{html.escape(str(t))}</span>' for t in key_terms
        )
        st.markdown(f"<div>{chips_html}</div>", unsafe_allow_html=True)

    objectives = study_notes.get("learning_objectives") or []
    if objectives:
        st.markdown(
            '<div class="edu-section-label">Learning Objectives</div>', unsafe_allow_html=True
        )
        rows_html: list[str] = []
        for idx, obj in enumerate(objectives, start=1):
            if isinstance(obj, str):
                text = html.escape(obj)
                pill = ""
            else:
                text = html.escape(str(obj.get("objective", "")))
                tax = obj.get("taxonomy_level")
                cites = obj.get("citations") or []
                pages = ", ".join(
                    f"p.{html.escape(str(c.get('page_number')))}"
                    for c in cites
                    if isinstance(c, dict) and c.get("page_number") is not None
                )
                pill_text = pages or (str(tax) if tax else "")
                pill = (
                    f' <span class="edu-page-pill">{html.escape(pill_text)}</span>'
                    if pill_text
                    else ""
                )
            rows_html.append(
                f'<div class="edu-objective-row"><span class="edu-objective-num">{idx}</span>'
                f"<span>{text}{pill}</span></div>"
            )
        st.markdown("".join(rows_html), unsafe_allow_html=True)

    key_points = study_notes.get("key_points") or []
    if key_points:
        st.markdown('<div class="edu-section-label">Key Takeaways</div>', unsafe_allow_html=True)
        for kp in key_points:
            st.markdown(f"- {kp}")

    topics = study_notes.get("topic_explanations") or []
    if topics:
        st.markdown(
            '<div class="edu-section-label">Detailed Topic Explanations</div>',
            unsafe_allow_html=True,
        )
        for idx, topic in enumerate(topics, start=1):
            title = topic.get("topic_title") or topic.get("topic") or f"Topic {idx}"
            with st.expander(title, expanded=(idx == 1)):
                st.write(topic.get("explanation", ""))
                points = topic.get("key_points") or topic.get("definitions") or []
                if points:
                    st.markdown("**Key Concepts & Definitions**")
                    for pt in points:
                        st.markdown(f"- {pt}")
                examples = topic.get("examples") or []
                if examples:
                    st.markdown("**Examples**")
                    for ex in examples:
                        st.markdown(f"- {ex}")
                render_citations_list(topic.get("citations"), title="Topic References")

    unsupported = study_notes.get("unsupported_topics") or []
    if unsupported:
        st.warning(
            "Topics omitted due to insufficient textbook evidence: " + ", ".join(unsupported)
        )

    render_citations_list(study_notes.get("citations"), title="Primary Chapter Citations")


def render_mcq_card(
    question: dict[str, Any],
    index: int,
    *,
    show_answers: bool = False,
    show_citations: bool = True,
) -> None:
    """Render a QuizQuestion supporting both identifier and label option schemas."""
    q_type = (question.get("question_type") or "mcq").upper()
    diff = question.get("difficulty") or "Medium"
    q_text = question.get("question_text") or ""

    stem = (
        '<div class="edu-question-stem">'
        '<div class="edu-q-head">'
        f'<span class="edu-q-num">Question {index} &middot; {html.escape(q_type)}</span>'
        f'<span class="edu-badge edu-badge-neutral">{html.escape(str(diff))}</span>'
        "</div>"
        f'<div style="font-size:0.95rem;font-weight:500;color:#0F172A;line-height:1.45;">{html.escape(q_text)}</div>'
        "</div>"
    )
    st.markdown(stem, unsafe_allow_html=True)

    options = question.get("options") or []
    correct_ans = question.get("correct_answer")
    if options:
        tiles: list[str] = []
        for opt in options:
            label = str(opt.get("identifier") or opt.get("label") or "")
            text = str(opt.get("text", ""))
            is_correct = show_answers and label == correct_ans
            css_cls = "edu-option-row edu-option-correct" if is_correct else "edu-option-row"
            mark = " (Correct)" if is_correct else ""
            tiles.append(
                f'<div class="{css_cls}"><strong>{html.escape(label)}.</strong> '
                f"{html.escape(text)}{html.escape(mark)}</div>"
            )
        st.markdown("".join(tiles), unsafe_allow_html=True)

    if show_answers:
        if not options:
            st.success(f"**Model Answer:** {correct_ans or ''}")
        explanation = question.get("explanation")
        if explanation:
            st.info(f"**Explanation:** {explanation}")

    if show_citations:
        render_citations_list(question.get("citations"), title="Question Citations")


def render_quiz_review_summary(
    accuracy_review: dict[str, Any] | None,
    *,
    a2a_override: dict[str, Any] | None = None,
) -> None:
    """Render AccuracyReview and A2A specialist verification details cleanly."""
    if not accuracy_review:
        st.caption("No accuracy review record attached.")
        return

    verdict = accuracy_review.get("overall_verdict") or "UNKNOWN"
    a2a = a2a_override or accuracy_review.get("specialist_verification") or {}

    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.caption("Accuracy Verdict")
        render_badge(verdict)
    with col2:
        if "notes_accuracy_score" in accuracy_review:
            st.metric(
                "Notes / Quiz Accuracy",
                f"{accuracy_review.get('notes_accuracy_score', 0):.0%} / {accuracy_review.get('quiz_accuracy_score', 0):.0%}",
            )
        else:
            st.metric(
                "Citations Grounded", "Yes" if accuracy_review.get("citations_grounded") else "No"
            )
    with col3:
        st.metric("Unsupported Claims", len(accuracy_review.get("unsupported_claims") or []))
    with col4:
        conf = a2a.get("confidence_score")
        st.metric(
            "A2A Confidence", f"{float(conf):.2f}" if conf is not None else a2a.get("status", "N/A")
        )

    summary = accuracy_review.get("summary")
    if summary:
        st.markdown(
            f'<div class="edu-callout">{html.escape(str(summary))}</div>', unsafe_allow_html=True
        )

    q_reviews = accuracy_review.get("question_reviews") or []
    if q_reviews:
        with st.expander(f"Per-Question Reviewer Audit ({len(q_reviews)})", expanded=False):
            for qr in q_reviews:
                st.markdown(
                    f"- **{qr.get('question_id')}** (`{qr.get('verdict')}`): {qr.get('feedback', '')}"
                )

    if a2a:
        with st.expander("External A2A Specialist Verification", expanded=False):
            c1, c2, c3 = st.columns(3)
            c1.write(f"**Specialist:** {a2a.get('specialist_name', 'Unknown')}")
            c2.write(f"**Verdict:** {a2a.get('verdict', 'Unknown')}")
            c3.write(f"**Status:** {a2a.get('status', 'N/A')}")

            if a2a.get("conflict_detected"):
                st.warning(
                    f"Conflict detected with local reviewer: {a2a.get('conflict_reason') or 'Inspect reviewer notes'}"
                )
            if a2a.get("task_id"):
                st.caption(f"A2A Task ID: `{a2a.get('task_id')}`")
            if a2a.get("comments"):
                st.write(a2a.get("comments"))
