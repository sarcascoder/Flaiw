#!/usr/bin/env python3
"""
Chat with a local GGUF model about a processed document. Optional safe web lookup.

Usage:
  # First, run the pipeline to produce OCR text files
  python scripts/run_pipeline.py --input-dir data/raw/sample_test --batch-id batch1

  # Then chat referencing a specific file_id
  python scripts/chat_with_document.py \
    --model models/qwen/qwen2-7b-instruct-q4_k_m.gguf \
    --doc-ocr data/processed/batch1/ocr_text/sample_sale_deed_XXXX.txt \
    [--allow-web --url https://example.com]
"""
import argparse
import os
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).parent.parent / "src"))

from assistant.doc_chat import ChatState, load_document_text, simple_retrieve_snippets, build_messages
from tools.web_check import fetch_url
from security.privacy_guard import apply_requests_blocking, no_network


def parse_args():
    p = argparse.ArgumentParser(description="Local chat about a document with optional safe web lookup")
    p.add_argument("--model", required=True, help="Path to GGUF model file")
    p.add_argument("--doc-ocr", required=True, help="Path to the OCR text file for the document")
    p.add_argument("--ctx", type=int, default=4096)
    p.add_argument("--n-gpu-layers", type=int, default=0)
    p.add_argument("--threads", type=int, default=4)
    p.add_argument("--allow-web", action="store_true", help="Allow safe web lookup (only allowed domains)")
    p.add_argument("--url", action="append", default=[], help="URL to fetch for authenticity checks (may repeat)")
    return p.parse_args()


def maybe_fetch_web(allow_web: bool, urls: list[str]) -> str:
    if not allow_web or not urls:
        return ""
    out_parts = []
    for u in urls:
        ok, text = fetch_url(u)
        out_parts.append(f"URL: {u}\nOK: {ok}\n{text[:1000]}")
    return "\n\n".join(out_parts)


@no_network
def main():
    args = parse_args()
    apply_requests_blocking()

    # Load model
    try:
        from llama_cpp import Llama
    except Exception as e:
        print("llama-cpp-python is required. See models/README.md for install tips.")
        print(f"Import error: {e}")
        sys.exit(1)

    model_path = Path(args.model)
    if not model_path.exists():
        print(f"Model not found: {model_path}")
        sys.exit(1)

    llm = Llama(
        model_path=str(model_path),
        n_ctx=args.ctx,
        n_gpu_layers=args.n_gpu_layers,
        n_threads=args.threads,
        embedding=False,
        logits_all=False,
        verbose=False,
    )

    # Load document OCR text
    doc_text = load_document_text(args.doc_ocr)
    state = ChatState(doc_text=doc_text)

    print("Chat is ready. Ask about the document (Ctrl+C to exit).\n"
        "Commands: /fetch <url> to add a web page (allowed domains only), /allow <host1,host2> to set allowlist in-session.")

    # Seed optional findings from CLI URLs
    web_findings_acc = maybe_fetch_web(args.allow_web, args.url) if args.allow_web else ""

    try:
        while True:
            question = input("You: ").strip()
            if not question:
                continue

            # Handle in-session commands
            if question.startswith("/allow "):
                hosts = question[len("/allow "):].strip()
                if hosts:
                    os.environ["ALLOWED_DOMAINS"] = hosts
                    apply_requests_blocking()
                    print(f"Set ALLOWED_DOMAINS to: {hosts}")
                continue
            if question.startswith("/fetch "):
                url = question[len("/fetch "):].strip()
                if not url:
                    print("Usage: /fetch https://example.com")
                    continue
                ok, text = fetch_url(url)
                prefix = f"URL: {url}\nOK: {ok}\n"
                web_findings_acc = (web_findings_acc + "\n\n" + prefix + (text[:1000])).strip()
                print(f"Fetched {(len(text) if ok else 0)} chars from {url}")
                continue

            # Retrieve doc snippets
            snippets = simple_retrieve_snippets(state.doc_text, question)

            # Optionally fetch allowed web pages (never send doc data)
            web_findings = web_findings_acc

            messages = build_messages(
                system_prompt=state.system_prompt,
                history=state.history,
                question=question,
                doc_snippets=snippets,
                web_findings=web_findings or None,
            )

            out = llm.create_chat_completion(messages=messages, temperature=0.4)
            reply = out["choices"][0]["message"]["content"]
            print(f"Assistant: {reply}\n")

            state.history.append({"role": "user", "content": question})
            state.history.append({"role": "assistant", "content": reply})
    except KeyboardInterrupt:
        print("\nExiting.")


if __name__ == "__main__":
    main()
