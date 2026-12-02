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

st.set_page_config(
    page_title="Document Library — EduAgent", page_icon=":material/folder_managed:", layout="wide"
)
inject_global_styles()
render_sidebar()

render_page_header(
    title="Document Library",
    subtitle="Search indexed textbook PDFs, inspect extracted sections & page counts, and manage vector store records.",
    breadcrumb="Teacher Studio",
)

if not render_auth_banner(require_teacher=True):
    st.stop()

client = get_api_client(allow_teacher_auth=True)

if st.session_state.get("dl_flash_msg"):
    st.success(st.session_state.pop("dl_flash_msg"))


@st.dialog("Delete Document?")
def _confirm_delete_dialog(doc_id: str, filename: str) -> None:
    st.warning(
        f"Deleting **{filename}** (`{doc_id}`) permanently removes the SQLite document record and its ChromaDB embeddings."
    )
    c1, c2 = st.columns(2)
    if c1.button("Confirm Delete", type="primary", width="stretch"):
        try:
            res = client.delete_document(doc_id)
            st.session_state["dl_flash_msg"] = (
                f"Deleted `{filename}` ({res.get('vectors_deleted', 0)} vectors removed)."
            )
            if st.session_state.get("dl_selected_id") == doc_id:
                st.session_state["dl_selected_id"] = None
        except APIError as exc:
            st.error(f"Delete failed ({exc.status_code}): {exc.message}")
            return
        st.rerun()
    if c2.button("Cancel", width="stretch"):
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
    st.text_input(
        "Filter documents",
        placeholder="Search by filename, subject, or chapter...",
        label_visibility="collapsed",
    )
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
        "Adjust your filter or upload a new chapter PDF in Documents.",
    )
    st.stop()

col_list, col_detail = st.columns([3, 2])

with col_list:
    for doc in filtered:
        doc_id = str(doc.get("id"))
        with st.container(border=True):
            c1, c2, c3 = st.columns([4, 2, 2])
            c1.markdown(f"**{doc.get('filename')}**")
            c1.caption(
                f"{doc.get('subject') or 'General'} · {doc.get('chapter') or 'Untitled'} · "
                f"{doc.get('page_count', 0)} pages / {doc.get('chunk_count', 0)} chunks"
            )
            with c2:
                render_badge(doc.get("status"))
            with c3:
                b_view, b_del = st.columns(2)
                if b_view.button("Inspect", width="stretch", key=f"dl_inspect_{doc_id}"):
                    st.session_state["dl_selected_id"] = doc_id
                if b_del.button("Delete", width="stretch", key=f"dl_delete_{doc_id}"):
                    _confirm_delete_dialog(doc_id, str(doc.get("filename")))

with col_detail, st.container(border=True):
    st.markdown("**Document Inspector**")
    selected_id = st.session_state.get("dl_selected_id")
    if not selected_id:
        st.caption(
            "Select **Inspect** on any document to view full metadata and extracted sections."
        )
    else:
        try:
            detail = client.get_document(selected_id)
            st.markdown(f"**{detail.get('filename')}**")
            st.caption(f"ID: `{selected_id}`")
            d1, d2, d3 = st.columns(3)
            d1.metric("Size (KB)", f"{(detail.get('file_size_bytes', 0) / 1024):.1f}")
            d2.metric("Empty Pages", len(detail.get("empty_pages") or []))
            d3.metric("Image Pages", len(detail.get("image_only_pages") or []))

            sections = detail.get("sections") or []
            if sections:
                st.markdown("**Detected Sections**")
                for sec in sections:
                    st.markdown(f"- {sec}")
            if detail.get("pdf_metadata"):
                with st.expander("Raw PDF Metadata", expanded=False):
                    st.json(detail["pdf_metadata"])
        except APIError as exc:
            st.error(f"Could not fetch document details ({exc.status_code}): {exc.message}")
