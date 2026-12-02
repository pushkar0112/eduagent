"""Page 2: Teacher PDF Document Upload & Ingestion."""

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

MAX_UPLOAD_MB = 50.0

st.set_page_config(page_title="Upload Documents — EduAgent", page_icon="📄", layout="wide")
inject_global_styles()
render_sidebar()

render_page_header(
    title="Upload Textbook Documents",
    subtitle="Upload PDF textbook chapters for page-aware parsing, section detection, and ChromaDB indexing.",
    badge_status="teacher",
    badge_label="Teacher Endpoint",
)

if not render_auth_banner(require_teacher=True):
    st.stop()

client = get_api_client(allow_teacher_auth=True)

with st.form("pdf_upload_form"):
    uploaded_file = st.file_uploader(
        "Select a PDF textbook chapter",
        type=["pdf"],
        help=f"Maximum upload size enforced by backend configuration (typically {int(MAX_UPLOAD_MB)} MB).",
    )
    col_sub, col_chap = st.columns(2)
    with col_sub:
        subject = st.text_input("Subject (optional)", placeholder="e.g., Operating Systems")
    with col_chap:
        chapter = st.text_input("Chapter Title (optional)", placeholder="e.g., Virtual Memory")

    submitted = st.form_submit_button("Upload & Index PDF", type="primary")

if submitted:
    if uploaded_file is None:
        st.error("Please choose a PDF file before submitting.")
    else:
        file_bytes = uploaded_file.getvalue()
        size_mb = len(file_bytes) / (1024 * 1024)
        if not uploaded_file.name.lower().endswith(".pdf"):
            st.error("Only `.pdf` files are accepted.")
        elif len(file_bytes) == 0:
            st.error("The selected PDF file is empty (0 bytes).")
        elif size_mb > MAX_UPLOAD_MB:
            st.error(f"File size ({size_mb:.2f} MB) exceeds the {MAX_UPLOAD_MB:.0f} MB limit.")
        else:
            progress = st.progress(15, text="Uploading PDF to EduAgent backend...")
            try:
                result = client.upload_document(
                    filename=uploaded_file.name,
                    file_bytes=file_bytes,
                    subject=subject.strip() or None,
                    chapter=chapter.strip() or None,
                )
                progress.progress(85, text="Loading indexed document metadata...")
                doc_id = result.get("document_id")
                detail = client.get_document(doc_id) if doc_id else None
                progress.progress(100, text="Upload and indexing complete.")

                if result.get("duplicate"):
                    st.info(
                        result.get("message") or "Duplicate PDF detected; reused existing document."
                    )
                else:
                    st.success(
                        result.get("message") or "Document uploaded and indexed successfully."
                    )

                m1, m2, m3, m4 = st.columns(4)
                m1.metric("Document ID", str(doc_id or "")[:8] + "...")
                m2.metric("Status", result.get("status", "unknown"))
                m3.metric("Pages", result.get("page_count", 0))
                m4.metric("Indexed Chunks", result.get("chunk_count", 0))

                if detail:
                    with st.expander("Extracted Metadata & Sections", expanded=True):
                        st.write(f"**Full Document ID:** `{detail.get('id')}`")
                        st.write(f"**Empty Pages:** {detail.get('empty_pages') or []}")
                        st.write(f"**Image-Only Pages:** {detail.get('image_only_pages') or []}")
                        sections = detail.get("sections") or []
                        if sections:
                            st.markdown("**Detected Sections**")
                            for sec in sections:
                                st.markdown(f"- {sec}")
            except APIError as exc:
                progress.empty()
                st.error(f"Upload failed ({exc.status_code}): {exc.message}")
            except Exception as exc:
                progress.empty()
                st.error(f"Unexpected upload error: {exc}")

st.divider()
st.markdown("### Indexed Documents")
try:
    listing = client.list_documents(limit=50)
    docs = listing.get("documents") or []
    if not docs:
        render_empty_state(
            "No Indexed Documents Yet",
            "Uploaded PDFs will appear here once processed.",
        )
    else:
        for doc in docs:
            with st.container(border=True):
                c1, c2, c3 = st.columns([4, 2, 2])
                c1.markdown(f"**{doc.get('filename')}**")
                c1.caption(
                    f"ID: `{doc.get('id')}` | Subject: {doc.get('subject') or '-'} | Chapter: {doc.get('chapter') or '-'}"
                )
                c2.metric(
                    "Pages / Chunks", f"{doc.get('page_count', 0)} / {doc.get('chunk_count', 0)}"
                )
                with c3:
                    st.write("Status")
                    render_badge(doc.get("status"))
except APIError as exc:
    st.error(f"Could not load document list ({exc.status_code}): {exc.message}")
except Exception as exc:
    st.error(f"Failed to connect to backend: {exc}")
