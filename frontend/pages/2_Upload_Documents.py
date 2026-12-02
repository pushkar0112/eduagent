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

st.set_page_config(
    page_title="Documents — EduAgent", page_icon=":material/upload_file:", layout="wide"
)
inject_global_styles()
render_sidebar()

render_page_header(
    title="Upload Textbook Documents",
    subtitle="Ingest PDF course chapters for PyMuPDF page parsing, section detection, and ChromaDB indexing.",
    breadcrumb="Teacher Studio",
)

if not render_auth_banner(require_teacher=True):
    st.stop()

client = get_api_client(allow_teacher_auth=True)

col_upload, col_info = st.columns([3, 2])

with col_upload, st.container(border=True):
    st.markdown(
        """
        <div style="display:flex;align-items:center;gap:0.65rem;margin-bottom:0.65rem;">
          <div style="width:34px;height:34px;border-radius:8px;background:#EEF2FF;color:#4F46E5;display:flex;align-items:center;justify-content:center;">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
              <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/>
              <polyline points="14 2 14 8 20 8"/>
              <path d="M12 18v-6"/><path d="M9 15l3-3 3 3"/>
            </svg>
          </div>
          <div>
            <div style="font-weight:600;font-size:0.95rem;color:#0F172A;">PDF Chapter Ingestion</div>
            <div style="font-size:0.78rem;color:#64748B;">Supported: `.pdf` up to 50 MB &middot; Automatic page-aware chunking</div>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    with st.form("pdf_upload_form"):
        uploaded_file = st.file_uploader(
            "Drag and drop a textbook PDF here or click Browse Files",
            type=["pdf"],
            help="Text-based PDFs preserve page numbers and detected section headings.",
        )
        c_sub, c_chap = st.columns(2)
        with c_sub:
            subject = st.text_input("Subject (optional)", placeholder="e.g., Operating Systems")
        with c_chap:
            chapter = st.text_input("Chapter Title (optional)", placeholder="e.g., Virtual Memory")

        submitted = st.form_submit_button(
            "Upload & Index Document", type="primary", width="stretch"
        )

    if submitted:
        if uploaded_file is None:
            st.error("Select a PDF file before submitting.")
        else:
            file_bytes = uploaded_file.getvalue()
            size_mb = len(file_bytes) / (1024 * 1024)
            if not uploaded_file.name.lower().endswith(".pdf"):
                st.error("Only `.pdf` files are supported.")
            elif len(file_bytes) == 0:
                st.error("The selected PDF file is empty (0 bytes).")
            elif size_mb > MAX_UPLOAD_MB:
                st.error(f"File size ({size_mb:.2f} MB) exceeds the {MAX_UPLOAD_MB:.0f} MB limit.")
            else:
                progress = st.progress(20, text="Uploading PDF to FastAPI...")
                try:
                    result = client.upload_document(
                        filename=uploaded_file.name,
                        file_bytes=file_bytes,
                        subject=subject.strip() or None,
                        chapter=chapter.strip() or None,
                    )
                    progress.progress(80, text="Loading indexed document metadata...")
                    doc_id = result.get("document_id")
                    detail = client.get_document(doc_id) if doc_id else None
                    progress.progress(100, text="Indexing complete.")
                    st.session_state["last_uploaded_doc"] = {"result": result, "detail": detail}

                    if result.get("duplicate"):
                        st.info(
                            result.get("message")
                            or "Duplicate PDF detected; reused indexed document."
                        )
                    else:
                        st.success(
                            result.get("message") or "Document uploaded and indexed successfully."
                        )
                except APIError as exc:
                    progress.empty()
                    st.error(f"Upload failed ({exc.status_code}): {exc.message}")
                except Exception as exc:
                    progress.empty()
                    st.error(f"Unexpected upload error: {exc}")

with col_info, st.container(border=True):
    st.markdown("**Processing Status & Details**")
    last_up = st.session_state.get("last_uploaded_doc")
    if last_up:
        res = last_up["result"]
        detail = last_up.get("detail") or {}
        m1, m2 = st.columns(2)
        m1.metric("Pages Extracted", res.get("page_count", 0))
        m2.metric("Vector Chunks", res.get("chunk_count", 0))
        render_badge(res.get("status"), f"Status: {res.get('status', 'processed')}")
        st.caption(f"Document ID: `{res.get('document_id')}`")
        sections = detail.get("sections") or []
        if sections:
            st.markdown("**Detected Sections**")
            for sec in sections[:10]:
                st.markdown(f"- {sec}")
    else:
        st.caption(
            "Upload a chapter to view extraction counts, detected headings, empty/image-only page alerts, "
            "and ChromaDB chunk telemetry."
        )

with st.container(border=True):
    st.markdown("**Recently Uploaded Documents**")
    try:
        listing = client.list_documents(limit=50)
        docs = listing.get("documents") or []
        if not docs:
            render_empty_state("No Documents Yet", "Your uploaded textbook PDFs will appear here.")
        else:
            rows = [
                {
                    "Filename": d.get("filename"),
                    "Subject": d.get("subject") or "-",
                    "Chapter": d.get("chapter") or "-",
                    "Pages": d.get("page_count", 0),
                    "Chunks": d.get("chunk_count", 0),
                    "Status": d.get("status"),
                    "Document ID": d.get("id"),
                }
                for d in docs
            ]
            st.dataframe(rows, width="stretch", hide_index=True)
    except APIError as exc:
        st.error(f"Could not load document list ({exc.status_code}): {exc.message}")
    except Exception as exc:
        st.error(f"Failed to connect to backend: {exc}")
