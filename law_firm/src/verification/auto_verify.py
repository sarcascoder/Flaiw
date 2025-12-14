"""
Auto verification using configurable playbooks.
Chooses sites per document type and state, fills URL templates with extracted fields,
performs safe fetches via allowlist, and evaluates basic expectations.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Tuple, Optional
import re
import yaml

from tools.web_check import fetch_url


@dataclass
class AutoVerifyResult:
    checks: List[Dict]
    summary: str


def load_playbooks(path: str) -> Dict:
    p = Path(path)
    if not p.exists():
        return {"version": 1, "playbooks": {}}
    return yaml.safe_load(p.read_text())


def extract_fields_from_text(text: str) -> Dict[str, str]:
    t = text or ""
    fields: Dict[str, str] = {}
    # Document number (examples): SR/2024/001234, EC/2024/5678, generic patterns
    m = re.search(r"\b([A-Z]{2,3}/\d{4}/\d{3,8})\b", t, flags=re.IGNORECASE)
    if m:
        fields["document_number"] = m.group(1)
        # Try to parse year from the pattern
        ym = re.search(r"/(\d{4})/", m.group(1))
        if ym:
            fields["registration_year"] = ym.group(1)
    # Registration date: 15/03/2024 or 15-03-2024
    dm = re.search(r"\b(\d{1,2})[/-](\d{1,2})[/-](\d{4})\b", t)
    if dm:
        fields["registration_date"] = dm.group(0)
        fields.setdefault("registration_year", dm.group(3))
    # Survey number: 123/4 or 789/1
    sm = re.search(r"\b([0-9]{1,4}/[0-9A-Za-z]{1,4})\b", t)
    if sm:
        fields["survey_number"] = sm.group(1)
    # Periods for EC
    pf = re.search(r"Period\s+From:\s*(\d{1,2}/\d{1,2}/\d{4})", t, flags=re.IGNORECASE)
    pt = re.search(r"Period\s+To:\s*(\d{1,2}/\d{1,2}/\d{4})", t, flags=re.IGNORECASE)
    if pf:
        fields["period_from"] = pf.group(1)
    if pt:
        fields["period_to"] = pt.group(1)
    return fields


def fill_template(tpl: str, fields: Dict[str, str]) -> str:
    def repl(m):
        key = m.group(1)
        return fields.get(key, "")
    return re.sub(r"{{\s*([a-zA-Z0-9_]+)\s*}}", repl, tpl)


def evaluate_expectations(text: str, expects: Dict[str, List[str]], fields: Dict[str, str]) -> Tuple[bool, str]:
    # Replace placeholders in expectations
    def expand(xs: List[str]) -> List[str]:
        return [fill_template(x, fields) for x in xs]

    t = text or ""
    passed = False
    msgs = []
    if "any_contains" in expects:
        checks = expand(expects["any_contains"])
        ok = any(c.lower() in t.lower() for c in checks if c)
        passed = passed or ok
        msgs.append(f"any_contains: {ok} for {checks}")
    return passed, ". ".join(msgs)


def auto_verify_document(document_type: Optional[str], state: Optional[str], ocr_text: str, playbooks_path: str = "config/verification_playbooks.yaml") -> AutoVerifyResult:
    cfg = load_playbooks(playbooks_path)
    pbs = cfg.get("playbooks", {})
    dt = (document_type or "").lower()
    st = (state or "").lower()
    checks_cfg = pbs.get(dt, {}).get(st, [])
    if not checks_cfg:
        return AutoVerifyResult(checks=[], summary="No playbooks for this state/type")

    fields = extract_fields_from_text(ocr_text or "")
    results = []

    for check in checks_cfg:
        url = fill_template(check.get("url_template", ""), fields)
        domain = check.get("domain", "")
        ok, text = fetch_url(url)
        if not ok:
            results.append({
                "name": check.get("name"),
                "domain": domain,
                "url": url,
                "ok": False,
                "reason": text,
            })
            continue
        # Parse to text (basic)
        try:
            from bs4 import BeautifulSoup  # type: ignore
            parsed = BeautifulSoup(text, "html.parser").get_text(" ")
        except Exception:
            parsed = text
        passed, why = evaluate_expectations(parsed, check.get("expects", {}), fields)
        results.append({
            "name": check.get("name"),
            "domain": domain,
            "url": url,
            "ok": passed,
            "detail": why,
        })

    any_ok = any(r.get("ok") for r in results)
    summary = "At least one registry page indicates a match" if any_ok else "No registry page indicated a match"
    return AutoVerifyResult(checks=results, summary=summary)
