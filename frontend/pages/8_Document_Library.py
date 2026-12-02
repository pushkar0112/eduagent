"""Page 8: Teacher Document Library & Metadata Management."""

from __future__ import annotations

import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

import streamlit as st

from frontend.api_client import APIError
from frontend.auth import get_api_client
from frontend.components import (
    inject_global_styles,
    render_auth_banner,
    render_badge,
    render_empty_state,
    render_page_header,
    render_sidebar,
)

st.set_page_config(page_title="Document Library — EduAgent", page_icon="🗂️", layout="wide")
inject_global_styles()
render_sidebar()

render_page_header(
    title="Document Library",
    subtitle="Search uploaded PDF textbooks, inspect extracted sections & page counts, and remove outdated documents.",
    badge_status="teacher",
    badge_label="Teacher Library",
)

if not render_auth_banner(require_teacher=True):
    st.stop()

client = get_api_client(allow_teacher_auth=True)

if st.session_state.get("dl_flash_msg"):
    st.success(st.session_state.pop("dl_flash_msg"))


@st.dialog("Delete Document?")
def _confirm_delete_dialog(doc_id: str, filename: str) -> None:
    st.warning(
        f"Deleting **{filename}** (`{doc_id}`) removes both the SQLite document record and its ChromaDB vectors."
    )
    c1, c2 = st.columns(2)
    if c1.button("Confirm Delete", type="primary", use_container_width=True):
        try:
            res = client.delete_document(doc_id)
            st.session_state["dl_flash_msg"] = (
                f"Deleted `{filename}` ({res.get('vectors_deleted', 0)} vectors removed)."
            )
        except APIError as exc:
            st.error(f"Delete failed ({exc.status_code}): {exc.message}")
            return
        st.rerun()
    if c2.button("Cancel", use_container_width=True):
        st.rerun()


try:
    listing = client.list_documents(limit=100)
except APIError as exc:
    st.error(f"Could not fetch documents ({exc.status_code}): {exc.message}")
    st.stop()
except Exception as exc:
    st.error(f"Backend error: {exc}")
    st.stop()

docs = listing.get("documents") or []
query = (
    st.text_input("Filter by filename, subject, or chapter", placeholder="Type to filter...")
    .strip()
    .lower()
)

filtered = [
    d
    for d in docs
    if not query
    or query in str(d.get("filename", "")).lower()
    or query in str(d.get("subject") or "").lower()
    or query in str(d.get("chapter") or "").lower()
]

st.caption(f"Showing {len(filtered)} of {listing.get('total', len(docs))} indexed documents.")

if not filtered:
    render_empty_state(
        "No Matching Documents",
        "Adjust your search filter or upload a new PDF in Upload Documents.",
    )
    st.stop()

for doc in filtered:
    doc_id = str(doc.get("id"))
    with st.container(border=True):
        col1, col2, col3, col4 = st.columns([4, 2, 2, 2])
        col1.markdown(f"**{doc.get('filename')}**")
        col1.caption(
            f"ID: `{doc_id}` | Subject: {doc.get('subject') or '-'} | Chapter: {doc.get('chapter') or '-'}"
        )
        col2.metric("Pages / Chunks", f"{doc.get('page_count', 0)} / {doc.get('chunk_count', 0)}")
        with col3:
            st.write("Status")
            render_badge(doc.get("status"))
        with col4:
            if st.button("Inspect Details", use_container_width=True, key=f"dl_inspect_{doc_id}"):
                st.session_state["dl_selected_id"] = doc_id
            if st.button("Delete", use_container_width=True, key=f"dl_delete_{doc_id}"):
                _confirm_delete_dialog(doc_id, str(doc.get("filename")))

selected_id = st.session_state.get("dl_selected_id")
if selected_id:
    st.divider()
    st.markdown(f"### Document Details (`{selected_id}`)")
    try:
        detail = client.get_document(selected_id)
        d1, d2, d3 = st.columns(3)
        d1.metric("File Size (KB)", f"{(detail.get('file_size_bytes', 0) / 1024):.1f}")
        d2.metric("Empty Pages", len(detail.get("empty_pages") or []))
        d3.metric("Image-Only Pages", len(detail.get("image_only_pages") or []))
        sections = detail.get("sections") or []
        if sections:
            st.markdown("**Detected Sections**")
            for sec in sections:
                st.markdown(f"- {sec}")
        if detail.get("pdf_metadata"):
            with st.expander("PDF Metadata", expanded=False):
                st.json(detail["pdf_metadata"])
    except APIError as exc:
        st.error(f"Could not fetch document details ({exc.status_code}): {exc.message}")
