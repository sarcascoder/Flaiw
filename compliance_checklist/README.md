# Compliance Checklist Assistant

A small Python utility to answer compliance/document requirements for your scenario by:

1. Asking a local Ollama model (default: `deepseek-r1:8b`) which Acts/Rules/Regulations are applicable for your scenario.
2. Reading your local Act PDFs in this folder.
3. Extracting the concrete documents/registrations/licenses/IDs needed (with citations where possible).
4. Saving a consolidated result to `outputs/`.

## Setup

- macOS, Python 3.9+ recommended
- Install dependencies:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

- If you want to use a cloud fallback (DeepSeek remote), set your API key (safer than hard-coding):

```bash
export DEEPSEEK_API_KEY="sk-REPLACE_WITH_YOUR_KEY"

### Ollama (local LLM) setup

Ensure Ollama is installed and running, and pull the model:

```bash
ollama pull deepseek-r1:8b
# Optional: customize
export OLLAMA_BASE_URL="http://localhost:11434"
export OLLAMA_MODEL="deepseek-r1:8b"
```
```

> The user provided key can be used here, but storing secrets in code/repo is discouraged. Prefer environment variables.

## Run

From the `compliance_checklist` folder:

```bash
python app.py --query "I want to purchase a commercial building complex. What documents are required?"
```

Outputs will be written to `outputs/result_<timestamp>.json` and `outputs/result_<timestamp>.md`.

### Run the web UI

```bash
conda activate law
pip install -r requirements.txt  # if not already
python ui_server.py
# open http://localhost:8000
```

Type your question in the bar (e.g., “I want to sell my mutual fund units—what compliance checklist should I keep in mind?” or “I want to purchase a commercial building complex—what documents are required?”). The UI runs the same pipeline and renders a flat list of documents found, with refs and sources when available.

## Notes

- The script prefers a local Ollama server (`/api/generate`) and streams tokens until completion. If Ollama is not available, it falls back to the DeepSeek remote API (if `DEEPSEEK_API_KEY` is present).
- If no LLM is available, it will still parse PDFs and attempt a keyword-based heuristic extraction.
- Add/remove PDFs in this folder to control the local knowledge base.
