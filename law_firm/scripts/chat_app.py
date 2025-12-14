#!/usr/bin/env python3
"""
ChatGPT-like app: upload a document and chat about it with a local Qwen GGUF model.
Includes optional, safe web lookups to allowed domains for authenticity checks.
"""
import os
import re
import sys
from pathlib import Path
from typing import List, Dict

import streamlit as st  # type: ignore

# Add src to path
sys.path.append(str(Path(__file__).parent.parent / "src"))

from config import config  # type: ignore
from storage.backends import create_storage_backend  # type: ignore
from ingestion.document_ingestor import DocumentIngestor  # type: ignore
from ocr.ocr_processor import create_ocr_processor  # type: ignore
from assistant.doc_chat import load_document_text, simple_retrieve_snippets, build_messages  # type: ignore
from tools.web_check import fetch_url  # type: ignore
from verification.auto_verify import auto_verify_document  # type: ignore


def html_to_text(html: str) -> str:
    # Very naive HTML tag stripper to avoid extra deps
    return re.sub(r"<[^>]+>", " ", html)


def init_state():
    st.session_state.setdefault("model", None)
    st.session_state.setdefault("doc_text_path", None)
    st.session_state.setdefault("doc_text", "")
    st.session_state.setdefault("file_id", None)
    st.session_state.setdefault("history", [])  # list of {role, content}
    st.session_state.setdefault("web_findings", "")
    st.session_state.setdefault("allowed_domains", os.getenv("ALLOWED_DOMAINS", "localhost,127.0.0.1"))


def load_llm(model_path: str, n_ctx: int = 4096, n_gpu_layers: int = 0, threads: int = 4):
    try:
        from llama_cpp import Llama  # type: ignore
    except Exception as e:
        st.error("llama-cpp-python not installed. See models/README.md for macOS Metal support.")
        st.stop()
    mp = Path(model_path)
    if not mp.exists():
        st.error(f"Model not found: {mp}")
        st.stop()
    return Llama(
        model_path=str(mp), n_ctx=n_ctx, n_gpu_layers=n_gpu_layers, n_threads=threads, embedding=False, logits_all=False, verbose=False
    )


def run_ingest_ocr(uploaded_bytes: bytes, filename: str) -> Dict:
    storage = create_storage_backend(config.storage)
    ingestor = DocumentIngestor(storage)
    ocr = create_ocr_processor(config.ocr)

    uploads = Path("data/uploads"); uploads.mkdir(parents=True, exist_ok=True)
    tmp_path = uploads / filename
    tmp_path.write_bytes(uploaded_bytes)

    meta = ingestor.ingest_single_file(str(tmp_path))
    suffix = Path(filename).suffix
    local_tmp = Path("/tmp") / f"{meta.file_id}{suffix}"

    try:
        from storage.backends import LocalStorage  # type: ignore
    except Exception:
        LocalStorage = None  # type: ignore

    if LocalStorage and isinstance(storage, LocalStorage):
        Path(local_tmp).write_bytes(Path(meta.file_path).read_bytes())
    else:
        key = meta.file_path
        if key.startswith("s3://"):
            key = "/".join(key.split("/", 3)[3:])
        ok = storage.download_file(key, str(local_tmp))
        if not ok:
            raise RuntimeError(f"Failed to retrieve for OCR: {meta.file_path}")

    ocr_res = ocr.process_document(str(local_tmp))
    Path(local_tmp).unlink(missing_ok=True)

    out_dir = Path("data/processed/chat_app") / meta.file_id / "ocr_text"
    out_dir.mkdir(parents=True, exist_ok=True)
    ocr_text_path = out_dir / f"{meta.file_id}.txt"
    ocr_text_path.write_text(ocr_res.text or "")

    return {
        "meta": meta,
        "ocr_text_path": str(ocr_text_path),
        "ocr_engine": ocr_res.engine,
        "ocr_conf": ocr_res.confidence,
    }


def detect_intents(user_text: str) -> Dict[str, str]:
    t = user_text.lower()
    intents = {}
    if any(k in t for k in ["authentic", "genuine", "fake", "legality", "valid"]):
        intents["authenticity_check"] = "1"
    m = re.search(r"contains[\s\"]+(.+?)[\"\s\?]", t)
    if m:
        intents["presence_text"] = m.group(1)
    return intents


def presence_check(doc_text: str, phrase: str) -> str:
    if not phrase:
        return ""
    found = phrase.lower() in doc_text.lower()
    return f"Presence check for '{phrase}': {'FOUND' if found else 'NOT FOUND'}."


def main():
    st.set_page_config(page_title="Chat Legal Docs (Local)", layout="wide")
    init_state()

    with st.sidebar:
        st.header("Model & Network")
        default_model = "models/qwen/qwen2-1_5b-instruct-q4_k_m.gguf"
        model_path = st.text_input("GGUF model path", value=default_model)
        n_ctx = st.number_input("Context (n_ctx)", 1024, 8192, 4096, step=512)
        n_gpu_layers = st.number_input("GPU layers", 0, 50, 0, step=1)
        threads = st.number_input("CPU threads", 1, 16, 4, step=1)
        if st.button("Load / Reload Model"):
            st.session_state.model = load_llm(model_path, n_ctx=n_ctx, n_gpu_layers=n_gpu_layers, threads=threads)
            st.success("Model loaded")
        st.divider()
        st.subheader("Allowed Domains")
        hosts_csv = st.text_input("ALLOWED_DOMAINS", value=st.session_state.allowed_domains)
        if st.button("Apply Allowlist"):
            st.session_state.allowed_domains = hosts_csv
            os.environ["ALLOWED_DOMAINS"] = hosts_csv
            st.success(f"Allowlist set: {hosts_csv}")

    st.title("Chat with your legal document (local-only)")
    st.caption("Upload a document, ask questions, and optionally fetch public pages from allowed domains for authenticity checks. Document data is never sent to websites.")

    # Upload area
    up = st.file_uploader("Upload a document (.txt, .pdf, image)", type=["txt", "pdf", "png", "jpg", "jpeg", "tif", "tiff"], accept_multiple_files=False)
    if up is not None and st.button("Process & use in chat"):
        try:
            res = run_ingest_ocr(up.read(), up.name)
            st.session_state.doc_text_path = res["ocr_text_path"]
            st.session_state.doc_text = load_document_text(res["ocr_text_path"]) or ""
            st.session_state.file_id = res["meta"].file_id
            st.success(f"Processed file_id={st.session_state.file_id} (engine={res['ocr_engine']}, conf={res['ocr_conf']:.2f})")
        except Exception as e:
            st.error(f"Processing failed: {e}")

    # Chat messages
    chat_container = st.container()
    for msg in st.session_state.history:
        with chat_container:
            st.chat_message(msg["role"]).write(msg["content"]) 

    prompt = st.chat_input("Ask about correctness, parties, amounts, presence of text, etc.")
    if prompt and st.session_state.model is not None:
        # Record user message
        st.session_state.history.append({"role": "user", "content": prompt})
        with chat_container:
            st.chat_message("user").write(prompt)

        # Prepare context
        doc_text = st.session_state.doc_text or ""
        snippets = simple_retrieve_snippets(doc_text, prompt)
        intents = detect_intents(prompt)
        preface = []
        if "presence_text" in intents:
            preface.append(presence_check(doc_text, intents["presence_text"]))

        # Build messages
        # Optionally include accumulated web findings
        web_findings = st.session_state.web_findings or None
        messages = build_messages(
            system_prompt=("You are a helpful, cautious legal assistant for Indian property documents.\n"
                           "Provide evidence-based answers with clear caveats and cite URLs from Web Findings if used."),
            history=st.session_state.history,
            question=("\n".join(preface) + ("\n" if preface else "") + prompt),
            doc_snippets=snippets,
            web_findings=web_findings,
        )

        # Call model
        try:
            out = st.session_state.model.create_chat_completion(messages=messages, temperature=0.4)
            reply = out["choices"][0]["message"]["content"]
        except Exception as e:
            st.error(f"Model inference failed: {e}")
            st.stop()

        st.session_state.history.append({"role": "assistant", "content": reply})
        with chat_container:
            st.chat_message("assistant").write(reply)

    # Web fetch tools under chat
    st.divider()
    st.subheader("Optional web fetch (allowed domains only)")
    url = st.text_input("Fetch URL (must match ALLOWED_DOMAINS)")
    col1, col2, col3 = st.columns([1,1,1])
    with col1:
        if st.button("Fetch") and url:
            ok, text = fetch_url(url)
            snippet = html_to_text(text)[:1200]
            add = f"URL: {url}\nOK: {ok}\n{snippet}"
            st.session_state.web_findings = (st.session_state.web_findings + "\n\n" + add).strip()
            st.success(f"Fetched: {url} (ok={ok})")
    with col2:
        if st.button("Clear Web Findings"):
            st.session_state.web_findings = ""
    with col3:
        if st.button("Auto Verify via Playbooks"):
            if not st.session_state.doc_text:
                st.warning("Upload and process a document first.")
            else:
                # Use naive type/state detection from previous pipeline assumptions
                doc_type = None
                state = None
                # Try to infer from text (very naive)
                t = st.session_state.doc_text.lower()
                if any(w in t for w in ["rtc", "record of rights"]):
                    doc_type = "rtc"
                elif any(w in t for w in ["encumbrance", "ec"]):
                    doc_type = "encumbrance_certificate"
                elif any(w in t for w in ["sale deed", "deed"]):
                    doc_type = "sale_deed"
                # State hints
                if "karnataka" in t or "bengaluru" in t:
                    state = "karnataka"
                if "maharashtra" in t or "pune" in t or "mumbai" in t:
                    state = "maharashtra"
                res = auto_verify_document(doc_type, state, st.session_state.doc_text)
                # Append to web findings as human-readable log
                lines = [f"AutoVerify Summary: {res.summary}"]
                for c in res.checks:
                    lines.append(f"- {c.get('name')} [{c.get('domain')}] ok={c.get('ok')} url={c.get('url')} detail={c.get('detail') or c.get('reason')}")
                st.session_state.web_findings = (st.session_state.web_findings + "\n\n" + "\n".join(lines)).strip()
                st.success("Auto verification completed (see Web Findings below)")
    st.text_area("Web Findings", value=st.session_state.web_findings, height=180)


if __name__ == "__main__":
    # Offline defaults for HF (we use llama-cpp for model runtime)
    os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("HF_DATASETS_OFFLINE", "1")
    main()
