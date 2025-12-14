#!/usr/bin/env python3
import os
import json
from flask import Flask, request, jsonify, render_template

from app import run as pipeline_run, normalize_doc  # reuse existing pipeline


app = Flask(__name__, template_folder="templates", static_folder="static")


@app.route("/")
def index():
    return render_template("index.html")


def _flatten_findings(payload: dict):
    items = []
    seen = set()
    for src in payload.get("documents", []):
        source = src.get("source", "")
        for f in src.get("findings", []) or []:
            doc = f.get("document") or f.get("requirement")
            if not doc:
                continue
            key = normalize_doc(f"{source}|{doc}|{f.get('section_or_rule','')}")
            if key in seen:
                continue
            seen.add(key)
            items.append(
                {
                    "title": f.get("requirement") or (doc[:60] if doc else ""),
                    "document": doc,
                    "source": source,
                    "ref": f.get("section_or_rule", ""),
                    "who": f.get("who", ""),
                    "validity": f.get("validity_or_timeline", ""),
                    "notes": f.get("notes", ""),
                }
            )
    return items


@app.post("/api/ask")
def ask():
    data = request.get_json(force=True) or {}
    query = (data.get("query") or "").strip()
    if not query:
        return jsonify({"error": "query is required"}), 400

    folder = os.path.dirname(os.path.abspath(__file__))
    res = pipeline_run(query, folder, no_save=True)
    payload = res.get("payload")
    if not payload:
        # Fallback: if a non-ephemeral payload was returned somehow, read it
        with open(res["json"], "r", encoding="utf-8") as f:
            payload = json.load(f)

    items = _flatten_findings(payload)
    return jsonify(
        {
            "query": payload.get("query"),
            "acts": payload.get("acts", []) or payload.get("acts_suggested", []),
            "acts_raw": payload.get("acts_raw", ""),
            "acts_prompt_used": payload.get("acts_prompt_used", ""),
            "acts_first_hit": payload.get("acts_first_hit", []),
            "acts_first_raw": payload.get("acts_first_raw", ""),
            "first_hit_log": payload.get("first_hit_log"),
            "pdfs_selected": payload.get("pdfs_selected", []),
            "acts_unmatched": payload.get("acts_unmatched", []),
            "items": items,
            "output": {"mode": "ephemeral"},
        }
    )


if __name__ == "__main__":
    port = int(os.getenv("PORT", "8000"))
    app.run(host="0.0.0.0", port=port, debug=True)
