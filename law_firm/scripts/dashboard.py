#!/usr/bin/env python3
"""
Streamlit dashboard: upload a document, run local ingest+OCR, and chat with a local Qwen GGUF model.
Optional safe web lookup for authenticity checks using an allowlist.
"""
import os
import sys
from pathlib import Path
from typing import List

import streamlit as st

# Add src to path
sys.path.append(str(Path(__file__).parent.parent / "src"))

from config import config
from storage.backends import create_storage_backend
from ingestion.document_ingestor import DocumentIngestor
from ocr.ocr_processor import create_ocr_processor
from assistant.doc_chat import ChatState, load_document_text, simple_retrieve_snippets, build_messages
from tools.web_check import fetch_url
from security.privacy_guard import apply_requests_blocking


def init_session():
    if "model" not in st.session_state:
        st.session_state.model = None
    if "chat_state" not in st.session_state:
        st.session_state.chat_state = None
    if "ocr_text_path" not in st.session_state:
        st.session_state.ocr_text_path = None
    if "file_id" not in st.session_state:
        st.session_state.file_id = None
    if "web_findings" not in st.session_state:
        st.session_state.web_findings = ""
    if "allowed_domains" not in st.session_state:
        st.session_state.allowed_domains = os.getenv("ALLOWED_DOMAINS", "localhost,127.0.0.1")


def load_llm(model_path: str, n_ctx: int = 4096, n_gpu_layers: int = 0, threads: int = 4):
    try:
        from llama_cpp import Llama
    except Exception as e:
        st.error("llama-cpp-python not installed. See models/README.md for macOS Metal install tips.")
        st.stop()
    mp = Path(model_path)
    if not mp.exists():
        st.error(f"Model file not found: {mp}")
        st.stop()
    return Llama(
        model_path=str(mp), n_ctx=n_ctx, n_gpu_layers=n_gpu_layers, n_threads=threads, embedding=False, logits_all=False, verbose=False
    )


def run_ingest_ocr(uploaded_bytes: bytes, filename: str):
    # Persist uploaded file to temp
    suffix = Path(filename).suffix
    upload_dir = Path("data/uploads")
    upload_dir.mkdir(parents=True, exist_ok=True)
    tmp_path = upload_dir / filename
    tmp_path.write_bytes(uploaded_bytes)

    # Components
    storage = create_storage_backend(config.storage)
    ingestor = DocumentIngestor(storage)
    ocr = create_ocr_processor(config.ocr)

    # Ingest single
    meta = ingestor.ingest_single_file(str(tmp_path))

    # Prepare local tmp for OCR with proper suffix
    local_tmp = Path("/tmp") / f"{meta.file_id}{suffix}"

    try:
        from storage.backends import LocalStorage  # type: ignore
    except Exception:
        LocalStorage = None  # type: ignore

    if LocalStorage and isinstance(storage, LocalStorage):
        src = Path(meta.file_path)
        local_tmp.write_bytes(src.read_bytes())
    else:
        key = meta.file_path
        if key.startswith("s3://"):
            key = "/".join(key.split("/", 3)[3:])
        ok = storage.download_file(key, str(local_tmp))
        if not ok:
            raise RuntimeError(f"Failed to retrieve file for OCR: {meta.file_path}")

    # OCR
    result = ocr.process_document(str(local_tmp))
    local_tmp.unlink(missing_ok=True)

    # Store OCR text under data/processed/dashboard/<file_id>/ocr_text/<file_id>.txt
    out_dir = Path("data/processed/dashboard") / meta.file_id
    ocr_dir = out_dir / "ocr_text"
    ocr_dir.mkdir(parents=True, exist_ok=True)
    ocr_text_path = ocr_dir / f"{meta.file_id}.txt"
    (ocr_text_path).write_text(result.text or "")

    # Minimal extraction (mock)
    extracted = {}
    t = (result.text or "").lower()
    if "deed" in t:
        if "seller" in t:
            extracted["seller_name"] = "Mock Seller Name"
        if "buyer" in t or "purchaser" in t:
            extracted["buyer_name"] = "Mock Buyer Name"
        if "amount" in t or "price" in t:
            extracted["sale_amount"] = "Mock Amount"

    return meta, result, str(ocr_text_path), extracted


def set_allowed_domains(hosts_csv: str):
    st.session_state.allowed_domains = hosts_csv
    os.environ["ALLOWED_DOMAINS"] = hosts_csv
    apply_requests_blocking()


def safe_fetch(url: str):
    ok, text = fetch_url(url)
    prefix = f"URL: {url}\nOK: {ok}\n"
    snippet = text[:1000]
    st.session_state.web_findings = (st.session_state.web_findings + "\n\n" + prefix + snippet).strip()


def main():
    st.set_page_config(page_title="Legal Doc Assistant (Local)", layout="wide")
    init_session()

    st.title("Legal Document Assistant (Local-only)")
    st.caption("Upload, verify, and chat with a local Qwen model. Outbound network blocked by default.")

    # Sidebar: Model and network settings
    with st.sidebar:
        st.header("Model")
        default_model = "models/qwen/qwen2-1_5b-instruct-q4_k_m.gguf"
        model_path = st.text_input("GGUF model path", value=default_model)
        n_ctx = st.number_input("Context (n_ctx)", 1024, 8192, 4096, step=512)
        n_gpu_layers = st.number_input("GPU layers", 0, 50, 0, step=1)
        threads = st.number_input("CPU threads", 1, 16, 4, step=1)
        if st.button("Load / Reload Model"):
            st.session_state.model = load_llm(model_path, n_ctx=n_ctx, n_gpu_layers=n_gpu_layers, threads=threads)
            st.success("Model loaded")

        st.header("Network Allowlist")
        hosts_csv = st.text_input("ALLOWED_DOMAINS", value=st.session_state.allowed_domains)
        if st.button("Apply Allowlist"):
            set_allowed_domains(hosts_csv)
            st.success(f"Allowlist set: {hosts_csv}")

    # Main tabs
    tab1, tab2, tab3 = st.tabs(["1) Upload & Process", "2) Web Checks", "3) Chat"])

    with tab1:
        st.subheader("Upload a document")
        uploaded = st.file_uploader("Choose a file (.txt, .pdf, images)", type=["txt", "pdf", "png", "jpg", "jpeg", "tif", "tiff"]) 
        if uploaded is not None and st.button("Process Document"):
            try:
                meta, ocr_res, ocr_text_path, extracted = run_ingest_ocr(uploaded.read(), uploaded.name)
                st.session_state.ocr_text_path = ocr_text_path
                st.session_state.file_id = meta.file_id
                st.session_state.chat_state = ChatState(doc_text=load_document_text(ocr_text_path))
                st.success(f"Processed: {meta.original_filename} -> file_id={meta.file_id}")
                st.json({
                    "file_id": meta.file_id,
                    "mime_type": meta.mime_type,
                    "pages": meta.pages,
                    "ocr_engine": ocr_res.engine,
                    "ocr_confidence": ocr_res.confidence,
                    "extracted_fields": extracted,
                    "ocr_text_path": ocr_text_path,
                })
                with st.expander("OCR Text (preview)"):
                    preview = (ocr_res.text or "")[:2000]
                    st.text(preview)
            except Exception as e:
                st.error(f"Processing failed: {e}")

    with tab2:
        st.subheader("Optional Web Checks (safe)")
        st.caption("We never send your document to the web. Only GET public pages from allowed domains.")
        url = st.text_input("URL to fetch (must be in allowlist)")
        colA, colB = st.columns([1,1])
        with colA:
            if st.button("Fetch URL") and url:
                safe_fetch(url)
        with colB:
            if st.button("Clear Findings"):
                st.session_state.web_findings = ""
        st.text_area("Web Findings", value=st.session_state.web_findings, height=200)

    with tab3:
        st.subheader("Chat with the model about the document")
        if st.session_state.model is None:
            st.warning("Load a model from the sidebar first.")
        elif st.session_state.chat_state is None:
            st.warning("Process a document in the Upload tab first.")
        else:
            question = st.text_area("Your question", height=100, placeholder="Ask about correctness, parties, amounts, authenticity steps, etc.")
            if st.button("Ask") and question.strip():
                # Retrieve snippets and build messages
                snippets = simple_retrieve_snippets(st.session_state.chat_state.doc_text, question)
                messages = build_messages(
                    system_prompt=st.session_state.chat_state.system_prompt,
                    history=st.session_state.chat_state.history,
                    question=question,
                    doc_snippets=snippets,
                    web_findings=st.session_state.web_findings or None,
                )
                try:
                    out = st.session_state.model.create_chat_completion(messages=messages, temperature=0.4)
                    reply = out["choices"][0]["message"]["content"]
                except Exception as e:
                    st.error(f"Model inference failed: {e}")
                    st.stop()
                st.session_state.chat_state.history.append({"role": "user", "content": question})
                st.session_state.chat_state.history.append({"role": "assistant", "content": reply})
                st.markdown("**Assistant:**\n" + reply)
            if st.session_state.chat_state and st.session_state.chat_state.history:
                with st.expander("Conversation History"):
                    st.json(st.session_state.chat_state.history)


if __name__ == "__main__":
    # Configure offline settings early
    os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("HF_DATASETS_OFFLINE", "1")
    apply_requests_blocking()
    main()
