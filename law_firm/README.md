# Indian Legal Document Verification System

A scalable, privacy-first system for processing and verifying 20TB+ of Indian legal documents (land records, deeds, RTCs, etc.) with ML-powered extraction and government registry verification. Defaults to LOCAL-ONLY processing (no outbound network, no third-party OCR).

## Architecture Overview

```
Raw Documents (20TB) → Object Store → OCR Pipeline → ML Extraction → 
Government Verification → Human Review → Verified Results
```

## Key Features

- **Scalable ingestion**: Batch process 20TB+ documents
- **Hybrid OCR**: Tesseract + selective commercial OCR (Document AI/Textract)
- **ML Extraction**: Donut/LayoutLM for field extraction
- **Government connectors**: Per-state verification with caching
- **Human review loop**: Active learning for continuous improvement
- **Security**: Encryption, audit logs, RBAC

## Quick Start (Local-only by default)

1. **Setup environment**:
   ```bash
   python -m venv venv
   source venv/bin/activate  # On macOS/Linux
   pip install -r requirements.txt
   ```

2. **Configure settings** (local-only defaults already set):
   ```bash
   cp config/config.example.yaml config/config.yaml
   # Edit config.yaml with your settings
   ```

3. **Run sample ingestion**:
   ```bash
   python scripts/ingest_documents.py --input-dir /path/to/docs --batch-size 100
   ```

4. **Start processing pipeline** (egress blocked, OCR local):
   ```bash
   python scripts/run_pipeline.py --config config/config.yaml
   ```

## Project Structure

```
law_firm/
├── src/                    # Core application code
│   ├── ingestion/         # Document ingestion & preprocessing
│   ├── ocr/              # OCR processing
│   ├── extraction/       # ML field extraction
│   ├── verification/     # Government registry verification
│   ├── storage/          # Data storage & indexing
│   └── models/           # ML models & training
├── scripts/              # CLI tools & utilities
├── config/               # Configuration files
├── data/                 # Data directories
│   ├── raw/             # Original documents
│   ├── processed/       # Processed documents
│   └── labels/          # Training labels
├── notebooks/           # Jupyter notebooks for analysis
├── tests/               # Unit & integration tests
├── docker/              # Docker configurations
└── airflow/             # Airflow DAGs
```

## Privacy & Local-only Defaults

- Outbound network is blocked by default (see `privacy` in `config/config.yaml`).
- Third-party OCR fallback is disabled.
- Registries run in `cache_only` mode; no client data is sent externally.
- Hugging Face transformers run in offline mode; place model files under `models/`.

## Scaling to 20TB

- **Batch processing**: Documents split into manageable batches
- **Parallel OCR**: Multi-worker Tesseract processing
- **GPU inference**: Batched ML model inference
- **Caching**: Government API response caching
- **Monitoring**: Progress tracking and error handling

## States Supported

Initial focus on major states:
- Maharashtra
- Karnataka
- Tamil Nadu
- Gujarat
- Uttar Pradesh

## License

Proprietary - Legal document verification system