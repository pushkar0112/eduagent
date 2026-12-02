"""Source citation cards and retrieved evidence passage renderers."""

from __future__ import annotations

import html
import re
from typing import Any

import streamlit as st

_STRING_CITE_RE = re.compile(
    r"^\[?\s*Source:\s*(?P<doc>[^,\]]+?)(?:,\s*Page\s*(?P<page>\d+))?(?:,\s*Section:\s*(?P<sec>[^\]]+?))?\s*\]?$",
    re.IGNORECASE,
)


def parse_citation_entry(cite: Any) -> dict[str, Any]:
    """Normalize dict or string citations into a uniform mapping."""
    if isinstance(cite, dict):
        return {
            "document_name": cite.get("document_name") or cite.get("document_id") or "Document",
            "page_number": cite.get("page_number"),
            "section_heading": cite.get("section_heading") or cite.get("section_title"),
            "excerpt": cite.get("excerpt") or cite.get("text") or "",
        }
    raw = str(cite or "").strip()
    match = _STRING_CITE_RE.match(raw)
    if match:
        return {
            "document_name": (match.group("doc") or "Document").strip(),
            "page_number": match.group("page"),
            "section_heading": (match.group("sec") or "").strip() or None,
            "excerpt": "",
        }
    return {
        "document_name": "Source Reference",
        "page_number": None,
        "section_heading": None,
        "excerpt": raw,
    }


def render_citations_list(
    citations: list[Any] | None,
    *,
    title: str = "Source Citations",
    empty_message: str = "No citations attached.",
) -> None:
    """Render visually distinct, traceable textbook citation cards."""
    if not citations:
        st.caption(empty_message)
        return

    st.markdown(
        f'<div class="edu-section-label">{html.escape(title)}</div>', unsafe_allow_html=True
    )
    for idx, raw_cite in enumerate(citations, start=1):
        cite = parse_citation_entry(raw_cite)
        doc_name = cite["document_name"]
        page_num = cite["page_number"]
        section = cite["section_heading"]
        excerpt = cite["excerpt"]

        page_pill = (
            f'<span class="edu-page-pill">Page {html.escape(str(page_num))}</span>'
            if page_num is not None
            else ""
        )
        section_html = (
            f'<span style="font-weight:500;color:#64748B;">&middot; {html.escape(str(section))}</span>'
            if section
            else ""
        )
        excerpt_html = (
            f'<div class="edu-citation-excerpt">{html.escape(str(excerpt))}</div>'
            if excerpt
            else ""
        )
        card = (
            '<div class="edu-citation-card">'
            '<div class="edu-citation-meta">'
            f"<span>[{idx}] {html.escape(str(doc_name))} {section_html}</span>"
            f"{page_pill}"
            "</div>"
            f"{excerpt_html}"
            "</div>"
        )
        st.markdown(card, unsafe_allow_html=True)


def render_evidence_passages(passages: list[dict[str, Any]] | None) -> None:
    """Render retrieved RAG passages cleanly with similarity and page tags."""
    if not passages:
        st.info("No retrieved passages returned for this query.")
        return

    for idx, passage in enumerate(passages, start=1):
        doc_name = passage.get("document_name") or passage.get("document_id") or "Source"
        page = passage.get("page_number", "?")
        score = passage.get("similarity_score")
        section = passage.get("section_title") or ""
        score_str = f" · Score {float(score):.2f}" if score is not None else ""
        label = f"[{idx}] {doc_name} · Page {page}{score_str}"
        if section:
            label += f" ({section})"
        with st.expander(label, expanded=(idx == 1)):
            st.write(passage.get("text", ""))
