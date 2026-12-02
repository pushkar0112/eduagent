"""Source citation and retrieved evidence rendering helpers."""

from __future__ import annotations

import html
from typing import Any

import streamlit as st


def render_citations_list(
    citations: list[dict[str, Any]] | None,
    *,
    title: str = "Source Citations",
    empty_message: str = "No citations recorded for this item.",
) -> None:
    """Render normalized backend citation entries (both agent dicts and RAG CitationResponse)."""
    if not citations:
        st.caption(empty_message)
        return

    st.markdown(f"**{title}**")
    for idx, cite in enumerate(citations, start=1):
        if isinstance(cite, str):
            safe_text = html.escape(cite)
            st.markdown(
                f'<div class="edu-citation-item"><strong>[{idx}]</strong> {safe_text}</div>',
                unsafe_allow_html=True,
            )
            continue

        doc_name = cite.get("document_name") or cite.get("document_id") or "Document"
        page_num = cite.get("page_number")
        section = cite.get("section_heading") or cite.get("section_title")
        excerpt = cite.get("excerpt") or cite.get("text") or ""

        meta_parts = [f"<strong>[{idx}] {html.escape(str(doc_name))}</strong>"]
        if page_num is not None:
            meta_parts.append(f"Page {html.escape(str(page_num))}")
        if section:
            meta_parts.append(html.escape(str(section)))
        header = " &middot; ".join(meta_parts)

        excerpt_html = (
            f'<div style="color:#475569;margin-top:0.25rem;font-size:0.82rem;">{html.escape(str(excerpt))}</div>'
            if excerpt
            else ""
        )
        st.markdown(
            f'<div class="edu-citation-item">{header}{excerpt_html}</div>',
            unsafe_allow_html=True,
        )


def render_evidence_passages(passages: list[dict[str, Any]] | None) -> None:
    """Render raw RAG retrieved passages with similarity score and page number."""
    if not passages:
        st.info("No retrieved passages returned for this query.")
        return

    for idx, passage in enumerate(passages, start=1):
        doc_name = passage.get("document_name") or passage.get("document_id") or "Source"
        page = passage.get("page_number", "?")
        score = passage.get("similarity_score")
        section = passage.get("section_title") or ""
        score_str = f" | Similarity: {float(score):.2f}" if score is not None else ""
        label = f"[{idx}] {doc_name} — Page {page}{score_str}"
        if section:
            label += f" ({section})"
        with st.expander(label, expanded=(idx == 1)):
            st.write(passage.get("text", ""))
