"""Page 3: Study Materials — Editorial Reading Workspace & RAG Preview."""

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
    render_citations_list,
    render_empty_state,
    render_evidence_passages,
    render_page_header,
    render_sidebar,
)

st.set_page_config(
    page_title="Study Materials — EduAgent", page_icon=":material/menu_book:", layout="wide"
)
inject_global_styles()
render_sidebar()

render_page_header(
    title="Study Materials",
    subtitle="Focused reading workspace with executive summaries, key concepts, traceable textbook citations, and A2A verification.",
    breadcrumb="Learning",
)

teacher_authed = get_role() == "Teacher" and is_teacher_authenticated()
public_client = get_api_client(allow_teacher_auth=False)
teacher_client = get_api_client(allow_teacher_auth=True)


def _collect_all_citations(notes: dict) -> list:
    collected: list = []
    for cite in notes.get("citations") or []:
        if cite not in collected:
            collected.append(cite)
    for topic in notes.get("topic_explanations") or []:
        for cite in topic.get("citations") or []:
            if cite not in collected:
                collected.append(cite)
    return collected


def _render_reading_workspace(payload: dict) -> None:
    notes = payload.get("study_notes") or {}
    acc = payload.get("accuracy_review") or {}
    a2a = extract_a2a_details(payload)

    if not notes:
        render_empty_state(
            "No Study Notes Found", "This generation payload does not contain study notes."
        )
        return

    col_read, col_rail = st.columns([2.2, 1.05])

    with col_read:
        st.subheader(
            notes.get("chapter_name")
            or notes.get("chapter_title")
            or payload.get("chapter_name")
            or "Study Notes"
        )
        doc_label = payload.get("document_name") or payload.get("document_id") or "Course Document"
        st.caption(
            f"Document: **{doc_label}** · Request `{payload.get('request_id', '-')}` · "
            f"Difficulty: **{notes.get('difficulty_level', 'Medium')}**"
        )

        summary = notes.get("summary") or notes.get("chapter_summary")
        if summary:
            st.markdown(
                '<div class="edu-section-label">AI-Generated Explanation Overview</div>',
                unsafe_allow_html=True,
            )
            st.markdown(
                f'<div class="edu-callout">{html.escape(str(summary))}</div>',
                unsafe_allow_html=True,
            )

        key_terms = notes.get("key_terms") or []
        if not key_terms and isinstance(notes.get("important_definitions"), dict):
            key_terms = list(notes["important_definitions"].keys())
        if key_terms:
            st.markdown(
                '<div class="edu-section-label">Important Concepts</div>', unsafe_allow_html=True
            )
            chips_html = "".join(
                f'<span class="edu-chip">{html.escape(str(t))}</span>' for t in key_terms
            )
            st.markdown(f"<div>{chips_html}</div>", unsafe_allow_html=True)

        objectives = notes.get("learning_objectives") or []
        if objectives:
            st.markdown(
                '<div class="edu-section-label">Learning Objectives</div>', unsafe_allow_html=True
            )
            rows_html: list[str] = []
            for idx, obj in enumerate(objectives, start=1):
                if isinstance(obj, str):
                    text = html.escape(obj)
                    pill_text = ""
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
                page_pill = (
                    f' <span class="edu-page-pill">{html.escape(pill_text)}</span>'
                    if pill_text
                    else ""
                )
                rows_html.append(
                    f'<div class="edu-objective-row"><span class="edu-objective-num">{idx}</span>'
                    f"<span>{text}{page_pill}</span></div>"
                )
            st.markdown("".join(rows_html), unsafe_allow_html=True)

        key_points = notes.get("key_points") or []
        if key_points:
            st.markdown(
                '<div class="edu-section-label">Key Takeaways</div>', unsafe_allow_html=True
            )
            for kp in key_points:
                st.markdown(f"- {kp}")

        topics = notes.get("topic_explanations") or []
        if topics:
            st.markdown(
                '<div class="edu-section-label">Topic Deep Dives</div>', unsafe_allow_html=True
            )
            for idx, topic in enumerate(topics, start=1):
                title = topic.get("topic_title") or topic.get("topic") or f"Section {idx}"
                with st.expander(title, expanded=(idx == 1)):
                    st.write(topic.get("explanation", ""))
                    points = topic.get("key_points") or topic.get("definitions") or []
                    if points:
                        st.markdown("**Concept Highlights**")
                        for pt in points:
                            st.markdown(f"- {pt}")
                    examples = topic.get("examples") or []
                    if examples:
                        st.markdown("**Examples**")
                        for ex in examples:
                            st.markdown(f"- {ex}")
                    render_citations_list(topic.get("citations"), title="Section References")

        unsupported = notes.get("unsupported_topics") or []
        if unsupported:
            st.warning(
                "Topics omitted due to insufficient textbook support: " + ", ".join(unsupported)
            )

    with col_rail:
        with st.container(border=True):
            st.markdown("**Verification & Grounding**")
            wf_stat = payload.get("status") or payload.get("workflow_status") or "unknown"
            render_badge(wf_stat, f"Workflow: {wf_stat}")
            if acc:
                verdict = acc.get("overall_verdict") or "N/A"
                conf = a2a.get("confidence_score")
                m1, m2 = st.columns(2)
                with m1:
                    st.caption("Local Reviewer")
                    render_badge(verdict)
                with m2:
                    st.metric(
                        "A2A Confidence",
                        f"{float(conf):.2f}" if conf is not None else a2a.get("status", "N/A"),
                    )
                if a2a:
                    st.caption(
                        f"A2A Specialist: **{a2a.get('specialist_name', 'Question Verification Specialist')}** "
                        f"({a2a.get('verdict', 'Unknown')})"
                    )
                    if a2a.get("conflict_detected"):
                        st.warning(
                            a2a.get("conflict_reason") or "Conflict flagged with local reviewer."
                        )
                if acc.get("summary"):
                    st.caption(acc["summary"])
            else:
                st.caption("No accuracy review attached to this payload.")

        with st.container(border=True):
            all_citations = _collect_all_citations(notes)
            render_citations_list(
                all_citations,
                title=f"Citation Index ({len(all_citations)})",
                empty_message="No chapter citations found.",
            )


tab_read, tab_generate = st.tabs(["Reading Workspace", "Generate or Preview Pack"])

with tab_read:
    tracked = get_tracked_requests()
    known_ids = [item["request_id"] for item in tracked if item.get("request_id")]

    if teacher_authed:
        with contextlib.suppress(Exception):
            for item in teacher_client.list_pending_approvals():
                rid = item.get("request_id")
                if rid and rid not in known_ids:
                    known_ids.append(rid)

    qp_rid = str(st.query_params.get("request_id") or "").strip()
    if qp_rid and st.session_state.get("sm_qp_loaded") != qp_rid:
        with contextlib.suppress(Exception):
            st.session_state["sm_loaded_result"] = public_client.get_generation_result(qp_rid)
            st.session_state["sm_qp_loaded"] = qp_rid

    c_sel, c_in, c_btn = st.columns([2, 3, 1])
    selected_known = ""
    with c_sel:
        if known_ids:
            selected_known = st.selectbox(
                "Tracked Requests", options=[""] + known_ids, key="sm_known_request_select"
            )
        else:
            st.caption("Tracked Requests")
            st.write("None in session")
    with c_in:
        manual_request_id = st.text_input(
            "Request ID (UUID)",
            value=selected_known or qp_rid,
            placeholder="Paste Request ID UUID (e.g. 4cfb6cc7-...)",
            key="sm_request_id_input",
        ).strip()
    with c_btn:
        st.write("")
        st.write("")
        load_clicked = st.button(
            "Load Material", type="primary", width="stretch", key="sm_load_btn"
        )

    if load_clicked:
        if not manual_request_id:
            st.error("Enter a valid Request ID.")
        else:
            try:
                st.session_state["sm_loaded_result"] = public_client.get_generation_result(
                    manual_request_id
                )
            except APIError as exc:
                st.error(f"Failed to load generation result ({exc.status_code}): {exc.message}")
            except Exception as exc:
                st.error(f"Backend error: {exc}")

    loaded = st.session_state.get("sm_loaded_result")
    if loaded:
        _render_reading_workspace(loaded)
    else:
        render_empty_state(
            "Open a Study Pack",
            "Select a tracked Request ID or paste one above to launch the citation-grounded reading workspace.",
        )

with tab_generate:
    docs: list[dict] = []
    if teacher_authed:
        try:
            docs = teacher_client.list_documents(limit=100).get("documents") or []
        except APIError as exc:
            st.warning(f"Could not fetch document library: {exc.message}")

    with st.container(border=True):
        c_doc, c_topic, c_diff = st.columns([2, 2.5, 1])
        with c_doc:
            if docs:
                doc_options = {
                    f"{d.get('filename')} ({d.get('chapter') or '-'}) — {str(d.get('id'))[:8]}": str(
                        d.get("id")
                    )
                    for d in docs
                }
                choice = st.selectbox(
                    "Textbook Document", options=list(doc_options.keys()), key="sm_doc_select"
                )
                selected_doc_id = doc_options[choice]
            else:
                selected_doc_id = st.text_input(
                    "Document ID (UUID)",
                    placeholder="Paste Document ID UUID",
                    key="sm_manual_doc_id",
                ).strip()
        with c_topic:
            chapter_topic = st.text_input(
                "Chapter or Topic Focus",
                placeholder="e.g., Virtual Memory Paging",
                key="sm_chapter_topic",
            )
        with c_diff:
            difficulty = st.selectbox(
                "Difficulty", options=["Easy", "Medium", "Hard"], index=1, key="sm_difficulty"
            )

        c_prev, c_run = st.columns(2)
        with c_prev:
            preview_clicked = st.button(
                "Preview RAG Retrieval", width="stretch", key="sm_preview_btn"
            )
        with c_run:
            run_clicked = st.button(
                "Generate Multi-Agent Pack",
                type="primary",
                width="stretch",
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
                st.session_state["sm_preview_result"] = public_client.preview_generation(
                    document_id=selected_doc_id,
                    chapter_topic=chapter_topic.strip(),
                    difficulty=difficulty,
                )
            except APIError as exc:
                st.error(f"Preview failed ({exc.status_code}): {exc.message}")
            except Exception as exc:
                st.error(f"Preview error: {exc}")

    if run_clicked:
        if not selected_doc_id or not chapter_topic.strip():
            st.error("Both Document ID and Chapter/Topic are required.")
        else:
            with st.spinner("Running LangGraph + CrewAI + A2A specialist pipeline..."):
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
                        f"Generation finished (`{rid}`) — view the result in Reading Workspace."
                    )
                except APIError as exc:
                    st.error(f"Generation failed ({exc.status_code}): {exc.message}")
                except Exception as exc:
                    st.error(f"Generation request error: {exc}")

    preview_result = st.session_state.get("sm_preview_result")
    if preview_result:
        st.markdown("### Preview Output")
        render_badge(
            "ok" if preview_result.get("sufficient_evidence") else "warning",
            "Evidence Sufficient"
            if preview_result.get("sufficient_evidence")
            else "Limited Evidence",
        )
        _render_reading_workspace(
            {
                "request_id": "preview",
                "document_id": selected_doc_id,
                "status": "preview",
                "study_notes": preview_result.get("study_notes"),
            }
        )
        with st.expander("Retrieved Textbook Passages", expanded=False):
            render_evidence_passages(preview_result.get("retrieved_passages"))
