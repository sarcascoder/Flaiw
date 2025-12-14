#!/usr/bin/env python3
"""
Compliance Checklist Assistant

What it does
- Takes a user scenario (e.g., "I want to purchase a commercial building complex—what documents are required?" or "I want to sell my funds—what compliance checklist should I keep in mind?").
- Calls a local LLM (Ollama preferred, DeepSeek fallback) to get a list of applicable Acts/Rules/Regulations.
- Reads local Act PDFs in this folder, extracts text, and asks the model to pull out concrete documents/registrations/licenses/IDs/permits/approvals required, with section citations where possible.
- Falls back to a simple keyword heuristic if the LLM is unavailable.
- Saves results to outputs/<timestamp>.json and outputs/<timestamp>.md and prints a short summary.

Setup
- Put your PDFs in this folder.
- Set environment variable DEEPSEEK_API_KEY with your API key.

Run
    python app.py --query "I want to purchase a commercial building complex. What documents are required?"

Note: This script uses only local files and the DeepSeek API; no other network access is required.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import textwrap
from dataclasses import dataclass
from datetime import datetime
from glob import glob
from typing import Dict, List, Optional, Any
import difflib

# ============== LLM Clients (Ollama local + DeepSeek fallback) ===============
try:
    from openai import OpenAI  # type: ignore
except Exception:  # pragma: no cover
    OpenAI = None  # lazy fallback handled later
try:  # Load environment from .env if present
    from dotenv import load_dotenv  # type: ignore
    load_dotenv()
except Exception:
    pass


@dataclass
class LLMResult:
    content: str
    raw: Optional[dict] = None


class OllamaClient:
    """Minimal client for the local Ollama /api/generate endpoint (NDJSON stream).

    Docs: https://github.com/ollama/ollama/blob/main/docs/api.md#generate-a-completion
    """

    def __init__(
        self,
        base_url: str = "http://localhost:11434",
        model: str = os.getenv("OLLAMA_MODEL", "deepseek-r1:8b"),
        timeout: float = float(os.getenv("OLLAMA_TIMEOUT", "60")),
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout

    def chat(
        self,
        prompt: str,
        system: Optional[str] = None,
        temperature: float = 0.2,
        json_mode: bool = False,
        max_tokens: Optional[int] = None,
    ) -> LLMResult:
        import httpx  # local import to avoid hard dep if not used

        # Compose a single prompt; no separate roles in this simple endpoint
        composed = prompt if not system else f"{system}\n\n{prompt}"
        num_predict = max_tokens or int(os.getenv("OLLAMA_NUM_PREDICT", "512"))
        data: Dict[str, Any] = {
            "model": self.model,
            "prompt": composed,
            # prefer non-streaming to avoid very long token loops on big prompts
            "stream": False,
            "options": {"temperature": temperature, "num_predict": num_predict},
        }
        if json_mode:
            # Hint the model to produce JSON; many Ollama models obey this flag
            data["format"] = "json"
        url = f"{self.base_url}/api/generate"

        with httpx.Client(timeout=self.timeout) as client:
            r = client.post(url, json=data)
            r.raise_for_status()
            obj = r.json()
            content = obj.get("response", "")
            return LLMResult(content=content, raw=obj)


class DeepSeekClient:
    def __init__(self, api_key: Optional[str] = None, base_url: str = "https://api.deepseek.com"):
        self.api_key = api_key or os.getenv("DEEPSEEK_API_KEY")
        if not self.api_key:
            raise RuntimeError(
                "No API key provided. Set DEEPSEEK_API_KEY environment variable."
            )
        if OpenAI is None:
            raise RuntimeError(
                "openai package not installed. Run: pip install openai"
            )
        self.client = OpenAI(api_key=self.api_key, base_url=base_url)

    def chat(
        self,
        prompt: str,
        system: Optional[str] = None,
        model: str = "deepseek-chat",
        temperature: float = 0.2,
        max_tokens: int = 1200,
    ) -> LLMResult:
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        resp = self.client.chat.completions.create(
            model=model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        content = resp.choices[0].message.content or ""
        return LLMResult(content=content, raw=resp.model_dump() if hasattr(resp, "model_dump") else None)


# =========================== PDF Text Extraction ============================

def extract_text_from_pdf(path: str) -> str:
    """Extract text from a PDF file using PyPDF2.

    Returns an empty string if extraction fails.
    """
    try:
        import PyPDF2  # type: ignore  # lazy import
    except Exception as e:  # pragma: no cover
        raise RuntimeError(
            "PyPDF2 is required. Install with: pip install PyPDF2"
        ) from e

    try:
        text_parts: List[str] = []
        with open(path, "rb") as f:
            reader = PyPDF2.PdfReader(f)
            for page in reader.pages:
                try:
                    txt = page.extract_text() or ""
                except Exception:
                    txt = ""
                if txt:
                    text_parts.append(txt)
        return "\n".join(text_parts)
    except Exception:
        return ""


def list_local_pdfs(folder: str) -> List[str]:
    return sorted(glob(os.path.join(folder, "*.pdf")))


def _slug(s: str) -> str:
    s = s.lower()
    s = re.sub(r"\(.*?\)", " ", s)
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return " ".join(s.split())


def _catalog_pdfs(folder: str) -> Dict[str, str]:
    """Return mapping of filename -> absolute path for PDFs in folder."""
    out: Dict[str, str] = {}
    for p in list_local_pdfs(folder):
        out[os.path.basename(p)] = p
    return out


from typing import Tuple

def _match_acts_to_pdfs(acts: List[str], catalog: Dict[str, str], threshold: float = 0.7) -> Tuple[List[str], List[str]]:
    """
    Try substring first; else fuzzy-match using difflib SequenceMatcher ratio.
    Returns (selected_pdf_paths, unmatched_act_names).
    """
    names = list(catalog.keys())
    selected: List[str] = []
    unmatched: List[str] = []
    used = set()
    for act in acts:
        a = _slug(act)
        hit = None
        # simple substring
        for n in names:
            if a and a in _slug(n):
                hit = n
                break
        if not hit:
            # fuzzy
            best = None
            best_score = 0.0
            for n in names:
                r = difflib.SequenceMatcher(None, a, _slug(n)).ratio()
                if r > best_score:
                    best, best_score = n, r
            if best_score >= threshold:
                hit = best
        if hit and hit not in used:
            used.add(hit)
            selected.append(catalog[hit])
        else:
            unmatched.append(act)
    return selected, unmatched


def chunk_text(text: str, max_chars: Optional[int] = None, max_chunks: Optional[int] = None) -> List[str]:
    # Defaults tuned for local 8B models unless overridden by env
    if max_chars is None:
        max_chars = int(os.getenv("CHUNK_MAX_CHARS", "3500"))
    if len(text) <= max_chars:
        return [text]
    chunks: List[str] = []
    step = max_chars
    for i in range(0, len(text), step):
        chunks.append(text[i : i + step])
        if max_chunks and len(chunks) >= max_chunks:
            break
    return chunks


# ============================= Prompts & Logic ==============================

SYSTEM_COMPLIANCE = (
    "You are a senior Indian legal compliance assistant."
    " Be precise, cite Act sections/rules if clearly visible, and limit answers to factual requirements."
)


def _parse_acts_list(raw_text: str) -> List[str]:
    acts: List[str] = []
    # Try JSON array first
    try:
        obj = json.loads(raw_text)
        if isinstance(obj, list):
            acts = [str(x).strip() for x in obj if str(x).strip()]
    except Exception:
        pass
    if not acts:
        for line in raw_text.splitlines():
            line = line.strip(" -•\t")
            if not line:
                continue
            line = re.sub(r"^\d+[\).\-\s]*", "", line).strip()
            if len(line) > 2:
                acts.append(line)
    # dedupe while preserving order
    seen = set()
    uniq: List[str] = []
    for a in acts:
        key = a.lower()
        if key not in seen:
            seen.add(key)
            uniq.append(a)
    return uniq[:30]


def _scenario_hint_candidates(scenario: str) -> List[str]:
    s = scenario.lower()
    # Minimal curated hints; user can add PDFs later
    PROPERTY = [
        "Registration Act, 1908",
        "Indian Stamp Act, 1899",
        "Transfer of Property Act, 1882",
        "Real Estate (Regulation and Development) Act, 2016 (RERA)",
        "Contract Act, 1872",
        "Income Tax Act, 1961",
        "Benami Transactions (Prohibition) Act, 1988",
        "FEMA, 1999 (for NRI transactions)",
        "Municipal Building Bye-laws (state-specific)",
    ]
    MANUFACTURING = [
        "Factories Act, 1948",
        "Environment (Protection) Act, 1986",
        "Water (Prevention and Control of Pollution) Act, 1974",
        "Air (Prevention and Control of Pollution) Act, 1981",
        "Food Safety and Standards Act, 2006 (FSSAI)",
        "Boilers Act, 1923",
        "ESI Act, 1948",
        "EPF Act, 1952",
        "Minimum Wages Act, 1948 / Code on Wages, 2019",
        "Shops and Establishments Act (state)",
    ]
    SECURITIES = [
        "SEBI Act, 1992",
        "Securities Contracts (Regulation) Act, 1956",
        "Depositories Act, 1996",
        "Companies Act, 2013",
        "SEBI (Mutual Funds) Regulations, 1996",
        "SEBI (Investment Advisers) Regulations, 2013",
        "Prevention of Money Laundering Act, 2002 (PMLA)",
        "FEMA, 1999",
    ]
    EMPLOYMENT = [
        "Code on Wages, 2019",
        "Code on Social Security, 2020",
        "Industrial Relations Code, 2020",
        "Occupational Safety, Health and Working Conditions Code, 2020",
        "Shops and Establishments Act (state)",
    ]

    if any(k in s for k in ["buy", "purchase", "sell property", "commercial building", "flat", "apartment", "office", "land"]):
        return PROPERTY
    if any(k in s for k in ["manufactur", "factory", "plant", "fssai", "processing", "industry"]):
        return MANUFACTURING
    if any(k in s for k in ["mutual fund", "fund", "sebi", "demat", "shares", "stock", "security", "ipo"]):
        return SECURITIES
    if any(k in s for k in ["employ", "hiring", "salary", "wage", "payroll", "hr", "worker"]):
        return EMPLOYMENT
    # Default broad set
    return ["Contract Act, 1872", "Income Tax Act, 1961", "IT Act, 2000", "Consumer Protection Act, 2019"]


def get_applicable_acts_with_retry(client: Any, scenario: str) -> Tuple[List[str], str, str, List[Dict[str, Any]], List[str], str]:
    """Return (final_acts, final_raw, prompt_used, attempts, acts_first_hit, acts_first_raw).
    Tries baseline, then hinted; last resort heuristic from hints. Also returns what the baseline (first) call produced.
    """
    attempts: List[Dict[str, Any]] = []
    acts_first_hit: List[str] = []
    acts_first_raw: str = ""
    # Baseline prompt
    q1 = (
        "Based on the user scenario below, list the Indian Acts/Rules/Regulations likely applicable to compliance and documentation.\n"
        "Return ONLY a JSON array of strings (exact statute or rule names). No commentary.\n\n"
        f"User scenario: {scenario}"
    )
    try:
        res1 = client.chat(prompt=q1, system=SYSTEM_COMPLIANCE, max_tokens=256, json_mode=True)
        raw1 = res1.content
        acts1 = _parse_acts_list(raw1)
        acts_first_hit = acts1
        acts_first_raw = raw1
        attempts.append({"variant": "baseline", "raw": raw1[:800]})
        if acts1:
            return acts1, raw1, "baseline", attempts, acts_first_hit, acts_first_raw
    except Exception as e:
        attempts.append({"variant": "baseline", "error": str(e)})

    # Hinted prompt using scenario candidates
    candidates = _scenario_hint_candidates(scenario)
    hint_block = "\n".join(f"- {c}" for c in candidates)
    q2 = (
        "Using ONLY the list below as candidates, choose the relevant Acts/Rules/Regulations for the scenario.\n"
        "Return ONLY a JSON array of strings (exact names). Do NOT add commentary.\n\n"
        f"Scenario: {scenario}\n\n"
        f"Candidate Acts list (non-exhaustive):\n{hint_block}\n"
    )
    try:
        res2 = client.chat(prompt=q2, system=SYSTEM_COMPLIANCE, max_tokens=256, json_mode=True)
        raw2 = res2.content
        acts2 = _parse_acts_list(raw2)
        attempts.append({"variant": "hinted", "raw": raw2[:800]})
        if acts2:
            return acts2, raw2, "hinted", attempts, acts_first_hit, acts_first_raw
    except Exception as e:
        attempts.append({"variant": "hinted", "error": str(e)})

    # Heuristic last resort: return candidates themselves (limited)
    attempts.append({"variant": "heuristic", "raw": "; ".join(candidates[:12])})
    return candidates[:12], "", "heuristic", attempts, acts_first_hit, acts_first_raw


def get_applicable_acts(client: Any, scenario: str) -> Tuple[List[str], str]:
    question = (
        "Based on the user scenario below, list the Indian Acts/Rules/Regulations likely applicable "
        "to compliance and documentation. Give ONLY a bullet list (max 20), one per line, containing "
        "the exact names of statutes or rules (no explanations).\n\n"
        f"User scenario: {scenario}"
    )
    res = client.chat(prompt=question, system=SYSTEM_COMPLIANCE, max_tokens=256)
    raw_text = res.content
    acts = _parse_acts_list(raw_text)
    return acts, raw_text


def build_extraction_prompt(doc_name: str, text_chunk: str, scenario: str) -> str:
    schema = {
        "source": doc_name,
        "findings": [
            {
                "requirement": "short title of requirement (e.g., Registration of Sale Deed)",
                "document": "document/license/ID required (e.g., Sale Deed, Factory License Form 2, KYC, PAN)",
                "section_or_rule": "e.g., Section 6 or Rule 4, if clear",
                "who": "applicant or authority involved",
                "validity_or_timeline": "if mentioned",
                "notes": "1–2 line clarification; keep concise"
            }
        ]
    }
    return textwrap.dedent(
        f"""
        From the Act excerpt below, extract only the concrete documents, registrations, licenses,
        IDs, permits, or approvals required relevant to the user's scenario. Consider entity setup,
        transactions, sectoral regulations, labour/safety (if applicable), environment, taxation,
        identity/KYC, approvals/consents/NOCs, and filings—ONLY if indicated or reasonably implied
        by the Act text.

        - Output STRICT JSON only (no commentary) matching this schema:\n{json.dumps(schema, ensure_ascii=False, indent=2)}
        - If a field isn't clear, use an empty string.
        - Cite Section/Rule numbers only if clearly visible in the text.
        - Keep 5–20 of the most relevant findings per chunk; be precise and avoid duplication.

        SCENARIO: {scenario}
        SOURCE FILE: {doc_name}

        ACT EXCERPT START
        {text_chunk}
        ACT EXCERPT END
        """
    ).strip()


def extract_requirements_from_pdfs(
    client: Optional[Any],
    folder: str,
    scenario: str,
    use_llm: bool = True,
    pdf_paths: Optional[List[str]] = None,
) -> List[dict]:
    results: List[dict] = []
    pdfs = pdf_paths if pdf_paths is not None else list_local_pdfs(folder)
    for pdf in pdfs:
        doc_name = os.path.basename(pdf)
        text = extract_text_from_pdf(pdf)
        if not text:
            continue
        if use_llm and client is not None:
            all_findings: List[dict] = []
            max_chunks = int(os.getenv("MAX_CHUNKS_PER_DOC", "3"))
            for i, chunk in enumerate(chunk_text(text, max_chars=None, max_chunks=max_chunks), start=1):
                print(f"[info] Analyzing {doc_name} chunk {i} (len={len(chunk)} chars)")
                prompt = build_extraction_prompt(doc_name, chunk, scenario)
                try:
                    llm_res = client.chat(
                        prompt=prompt,
                        system=SYSTEM_COMPLIANCE,
                        json_mode=True,
                        max_tokens=int(os.getenv("EXTRACT_MAX_TOKENS", "600")),
                    )
                    data = json.loads(llm_res.content)
                    if isinstance(data, dict) and isinstance(data.get("findings"), list):
                        all_findings.extend(data["findings"])  # type: ignore
                except Exception:
                    # fall back to heuristic for this chunk
                    print(f"[warn] LLM extraction failed on {doc_name} chunk {i}; using heuristic.")
                    all_findings.extend(heuristic_extract(chunk))
            results.append({"source": doc_name, "findings": dedupe_findings(all_findings)})
        else:
            # offline/heuristic mode
            findings = heuristic_extract(text)
            results.append({"source": doc_name, "findings": dedupe_findings(findings)})
    return results


def model_documents_for_unmatched_act(client: Any, act_name: str, scenario: str) -> dict:
    """Ask the LLM directly for required documents under a specific Act when no PDF matched.
    Returns a result dict with same shape as PDF extraction output.
    """
    schema = {
        "source": f"MODEL({act_name})",
        "findings": [
            {
                "requirement": "",
                "document": "",
                "section_or_rule": "",
                "who": "",
                "validity_or_timeline": "",
                "notes": ""
            }
        ]
    }
    prompt = textwrap.dedent(
        f"""
        The following Act had no local PDF match in the repository.
        Act: {act_name}
        Scenario: {scenario}
        Task: List the concrete documents, registrations, licenses, IDs, permits, or approvals required
        UNDER THIS ACT ONLY. When possible, include Section/Rule references.

        Return STRICT JSON only in this exact schema (no extra text):\n{json.dumps(schema, ensure_ascii=False, indent=2)}
        """
    ).strip()

    try:
        res = client.chat(prompt=prompt, system=SYSTEM_COMPLIANCE, json_mode=True, max_tokens=int(os.getenv("EXTRACT_MAX_TOKENS", "600")))
        data = json.loads(res.content)
        if isinstance(data, dict) and isinstance(data.get("findings"), list):
            return {"source": f"MODEL: {act_name}", "findings": dedupe_findings(data["findings"]) }
    except Exception:
        pass
    # fallback empty
    return {"source": f"MODEL: {act_name}", "findings": []}


def model_documents_for_scenario(client: Any, scenario: str) -> dict:
    """Model-only extraction when no Acts were returned; no PDF scanning."""
    schema = {
        "source": "MODEL(SCENARIO)",
        "findings": [
            {
                "requirement": "",
                "document": "",
                "section_or_rule": "",
                "who": "",
                "validity_or_timeline": "",
                "notes": ""
            }
        ]
    }
    prompt = textwrap.dedent(
        f"""
        Scenario: {scenario}
        Task: List the concrete documents, registrations, licenses, IDs, permits, approvals and filings
        that are generally required for this scenario in India. Include citations (Act/Rule/Reg) where clear.

        Return STRICT JSON only in this exact schema (no extra text):\n{json.dumps(schema, ensure_ascii=False, indent=2)}
        """
    ).strip()
    try:
        res = client.chat(prompt=prompt, system=SYSTEM_COMPLIANCE, json_mode=True, max_tokens=int(os.getenv("EXTRACT_MAX_TOKENS", "600")))
        data = json.loads(res.content)
        if isinstance(data, dict) and isinstance(data.get("findings"), list):
            data["findings"] = dedupe_findings(data["findings"])  # type: ignore
            return data
    except Exception:
        pass
    return {"source": "MODEL(SCENARIO)", "findings": []}


# ============================ Heuristic Fallback =============================

KEYWORDS = [
    # generic compliance
    r"licen[cs]e", r"registration", r"certificate", r"permit", r"consent", r"approval",
    r"noc", r"affidavit", r"undertaking", r"declaration", r"authorisation", r"intimation",
    r"id card", r"identity", r"proof", r"kyc", r"pan", r"aadhaar", r"gst", r"tan", r"cin",
    # labour & factory
    r"esi", r"epf", r"pf", r"labour", r"factory", r"fssai", r"pollution", r"pcb", r"boiler", r"safety", r"inspector",
    # property & building
    r"sale deed", r"title", r"encumbrance", r"occupancy", r"completion certificate", r"mutation", r"khata",
    # finance & securities
    r"sebi", r"mutual fund", r"aif", r"demat", r"dp", r"rta", r"insider trading", r"pms", r"nbfc", r"rbi", r"fema",
]
KW_RE = re.compile(r"|".join(KEYWORDS), re.IGNORECASE)


def heuristic_extract(text: str) -> List[dict]:
    findings: List[dict] = []
    # capture surrounding sentence for each keyword match
    sentences = re.split(r"(?<=[\.!?])\s+", text)
    for s in sentences:
        if KW_RE.search(s):
            findings.append(
                {
                    "requirement": "",
                    "document": s.strip()[:300],
                    "section_or_rule": "",
                    "who": "",
                    "validity_or_timeline": "",
                    "notes": "heuristic match"
                }
            )
            if len(findings) >= 25:
                break
    return findings


def normalize_doc(d: str) -> str:
    d = d.lower()
    d = re.sub(r"[^a-z0-9]+", " ", d).strip()
    return d


def dedupe_findings(findings: List[dict]) -> List[dict]:
    seen: set = set()
    out: List[dict] = []
    for f in findings:
        key = normalize_doc(f.get("document", "") + "|" + f.get("section_or_rule", ""))
        if key and key not in seen:
            seen.add(key)
            out.append(f)
    return out


# =============================== Presentation ===============================

def to_markdown(acts: List[str], doc_results: List[dict], scenario: Optional[str] = None) -> str:
    lines: List[str] = []
    title = f"# Compliance checklist for: {scenario}" if scenario else "# Compliance checklist"
    lines.append(title + "\n")
    if acts:
        lines.append("## Acts suggested (LLM)\n")
        for a in acts:
            lines.append(f"- {a}")
        lines.append("")
    lines.append("## Document requirements extracted from local Acts\n")
    for r in doc_results:
        lines.append(f"### {r['source']}")
        if not r.get("findings"):
            lines.append("- No clear document requirements found in the text.")
            continue
        for f in r["findings"]:
            title = f.get("requirement") or f.get("document")[:60]
            sec = f.get("section_or_rule", "")
            notes = f.get("notes", "")
            who = f.get("who", "")
            valid = f.get("validity_or_timeline", "")
            bullet = f"- {title}"
            details = []
            if f.get("document"):
                details.append(f"doc: {f['document']}")
            if sec:
                details.append(f"ref: {sec}")
            if who:
                details.append(f"who: {who}")
            if valid:
                details.append(f"validity: {valid}")
            if notes:
                details.append(f"notes: {notes}")
            if details:
                bullet += " — " + "; ".join(details)
            lines.append(bullet)
        lines.append("")
    return "\n".join(lines).strip() + "\n"


# ================================== Main ====================================

def run(query: str, folder: str, no_save: bool = False) -> Dict[str, Any]:
    # Initialize LLM client: prefer local Ollama, then DeepSeek remote
    client: Optional[Any] = None
    acts: List[str] = []
    acts_raw: str = ""
    # Try Ollama first
    try:
        client = OllamaClient(base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434"))
        # quick ping by running a tiny prompt
        _ = client.chat(prompt="ping", system="respond with 'ok'")
    except Exception as e:
        print(f"[warn] Ollama not available: {e}")
        client = None

    if client is None:
        try:
            client = DeepSeekClient()
        except Exception as e:
            print(f"[warn] DeepSeek client not available: {e}")

    acts_prompt_used = ""
    acts_attempts: List[Dict[str, Any]] = []
    acts_first_hit: List[str] = []
    acts_first_raw: str = ""
    if client is not None:
        try:
            acts, acts_raw, acts_prompt_used, acts_attempts, acts_first_hit, acts_first_raw = get_applicable_acts_with_retry(client, query)
        except Exception as e:
            print(f"[warn] Could not fetch acts from LLM: {e}")
    else:
        # Offline heuristic: propose acts from scenario hints so UI can still display applicable laws
        acts = _scenario_hint_candidates(query)
        acts_prompt_used = "heuristic-offline"
        acts_attempts = [{"variant": "heuristic-offline", "raw": "; ".join(acts[:12])}]

    # Select PDFs by matching act names; if acts empty, default to all
    # First-hit audit log (skip when no_save=True, used by UI)
    first_hit_log = None
    if not no_save:
        os.makedirs(os.path.join(folder, "outputs"), exist_ok=True)
        ts_audit = datetime.now().strftime("%Y%m%d_%H%M%S")
        first_hit_log = os.path.join(folder, "outputs", f"first_hit_{ts_audit}.json")
        try:
            with open(first_hit_log, "w", encoding="utf-8") as fh:
                json.dump({"query": query, "acts_raw": acts_raw, "acts": acts, "prompt_used": acts_prompt_used, "attempts": acts_attempts}, fh, ensure_ascii=False, indent=2)
            print(f"[info] first-hit saved: {os.path.basename(first_hit_log)}")
        except Exception as e:
            print(f"[warn] could not write first-hit log: {e}")
            first_hit_log = None

    # Strict gating: only scan PDFs if Acts were returned and matched
    pdf_catalog = _catalog_pdfs(folder)
    selected_pdfs: List[str] = []
    unmatched_acts: List[str] = []
    if acts:
        selected_pdfs, unmatched_acts = _match_acts_to_pdfs(acts, pdf_catalog)
        if not selected_pdfs:
            print("[info] No PDFs matched suggested Acts. Skipping PDF scan.")
    else:
        print("[info] No Acts returned by model; skipping PDF scan.")

    # Extract from matched PDFs only
    docs: List[dict] = []
    if selected_pdfs:
        docs.extend(extract_requirements_from_pdfs(client, folder, query, use_llm=(client is not None), pdf_paths=selected_pdfs))

    # For unmatched acts, ask the model directly to enumerate required documents under that Act
    if client is not None and unmatched_acts:
        for act_name in unmatched_acts:
            docs.append(model_documents_for_unmatched_act(client, act_name, query))

    # If no acts at all, do scenario-level model extraction (no PDFs)
    if client is not None and not acts:
        docs.append(model_documents_for_scenario(client, query))

    md = to_markdown(acts, docs, query)
    out = {
        "query": query,
        "acts": acts,
        "acts_raw": acts_raw,
        "acts_prompt_used": acts_prompt_used,
        "acts_attempts": acts_attempts,
        "acts_first_hit": acts_first_hit,
        "acts_first_raw": acts_first_raw,
        "first_hit_log": first_hit_log,
        "pdfs_selected": [os.path.basename(p) for p in selected_pdfs],
        "acts_unmatched": unmatched_acts,
        "documents": docs,
        "markdown": md,
    }

    # Save outputs unless running in ephemeral mode
    if not no_save:
        os.makedirs(os.path.join(folder, "outputs"), exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        json_path = os.path.join(folder, "outputs", f"result_{ts}.json")
        md_path = os.path.join(folder, "outputs", f"result_{ts}.md")
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=2)
        with open(md_path, "w", encoding="utf-8") as f:
            f.write(md)
        return {"json": json_path, "markdown": md_path, "acts_count": len(acts)}
    else:
        # Ephemeral response for UI
        return {"payload": out, "acts_count": len(acts)}


def main():
    parser = argparse.ArgumentParser(description="Compliance checklist generator")
    parser.add_argument(
        "--query",
        default="I want to purchase a commercial building complex. What documents are required?",
        help="User request / scenario to guide extraction",
    )
    parser.add_argument(
        "--folder",
        default=os.path.dirname(os.path.abspath(__file__)),
        help="Folder containing the Acts PDFs",
    )
    args = parser.parse_args()

    res = run(args.query, args.folder)
    print("\nDone. Outputs:")
    print("- JSON:", res["json"]) 
    print("- Markdown:", res["markdown"]) 


if __name__ == "__main__":
    main()
