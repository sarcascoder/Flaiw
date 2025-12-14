"""
Document-aware chat helpers for local LLM interactions.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Dict, Optional


def load_document_text(path: str, max_chars: int = 200_000) -> str:
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"Document text not found: {path}")
    text = p.read_text(encoding="utf-8", errors="ignore")
    if len(text) > max_chars:
        text = text[:max_chars]
    return text


def simple_retrieve_snippets(doc_text: str, question: str, max_snippets: int = 6) -> List[str]:
    """Naive keyword-based retrieval: select sentences containing query terms."""
    q = question.lower()
    terms = [t for t in q.replace("?", " ").split() if len(t) > 3]
    if not terms:
        return [doc_text[:1200]]
    sentences = [s.strip() for s in doc_text.split("\n") if s.strip()]
    scored: List[tuple[int, str]] = []
    for s in sentences:
        ls = s.lower()
        score = sum(1 for t in terms if t in ls)
        if score > 0:
            scored.append((score, s))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [s for _, s in scored[:max_snippets]] or [doc_text[:1200]]


def build_messages(system_prompt: str,
                   history: List[Dict[str, str]],
                   question: str,
                   doc_snippets: List[str],
                   web_findings: Optional[str] = None) -> List[Dict[str, str]]:
    ctx = "\n\n".join(f"[Snippet {i+1}]\n{snip}" for i, snip in enumerate(doc_snippets))
    web = f"\n\n[Web Findings]\n{web_findings.strip()}" if web_findings else ""
    system = (
        system_prompt
        + "\n\n[Document Context]\n"
        + ctx
        + web
        + "\n\nInstructions:\n"
          "- Answer based only on the provided document context and (if present) web findings.\n"
          "- If information is insufficient, say so.\n"
          "- Do not disclose full PII; only minimal details necessary.\n"
          "- If discussing authenticity, clearly separate assumptions from evidence and cite the URLs you used.\n"
    )
    msgs = [{"role": "system", "content": system}]
    msgs.extend(history)
    msgs.append({"role": "user", "content": question})
    return msgs


@dataclass
class ChatState:
    history: List[Dict[str, str]] = field(default_factory=list)
    doc_text: str = ""
    system_prompt: str = (
        "You are a helpful legal document assistant for Indian property documents."
    )
