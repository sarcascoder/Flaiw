#!/usr/bin/env python3
"""
Check a single document end-to-end: ingest -> OCR -> simple extraction.
Respects local-only privacy guard (no network).

Usage:
  python scripts/check_document.py --file data/raw/sample_test/sample_sale_deed.txt --tenant demo --state MH
"""
import argparse
import json
import sys
from pathlib import Path

# Add src to path
sys.path.append(str(Path(__file__).parent.parent / "src"))

from config import config
from security.privacy_guard import configure_offline_transformers, apply_requests_blocking, no_network
from storage.backends import create_storage_backend
from ingestion.document_ingestor import DocumentIngestor
from ocr.ocr_processor import create_ocr_processor


def parse_args():
    p = argparse.ArgumentParser(description="Check a single document locally")
    p.add_argument("--file", required=True, help="Path to the input document")
    p.add_argument("--tenant", default=None, help="Tenant/client identifier")
    p.add_argument("--state", default=None, help="State jurisdiction")
    return p.parse_args()


def simple_extract_fields(text: str) -> dict:
    t = text.lower()
    fields = {}
    if "sale deed" in t or "deed" in t:
        if "seller" in t:
            fields["seller_name"] = "Mock Seller Name"
        if "buyer" in t or "purchaser" in t:
            fields["buyer_name"] = "Mock Buyer Name"
        if "amount" in t or "price" in t:
            fields["sale_amount"] = "Mock Amount"
    elif "rtc" in t or "record" in t:
        if "survey" in t:
            fields["survey_number"] = "Mock Survey Number"
        if "owner" in t:
            fields["owner_name"] = "Mock Owner Name"
    return fields


@no_network
def main():
    args = parse_args()
    # Enforce offline settings
    privacy_cfg = config.get('privacy', {})
    if privacy_cfg.get('transformers_offline', True):
        configure_offline_transformers()
    if privacy_cfg.get('outbound_network', False) is False:
        apply_requests_blocking()

    # Setup components
    storage = create_storage_backend(config.storage)
    ingestor = DocumentIngestor(storage)
    ocr = create_ocr_processor(config.ocr)

    # Ingest single file
    meta = ingestor.ingest_single_file(args.file, tenant=args.tenant, state=args.state)

    # Prepare local temp path with original suffix
    suffix = Path(meta.original_filename).suffix
    tmp_path = Path("/tmp") / f"{meta.file_id}{suffix}"

    # Download/copy to temp
    try:
        from storage.backends import LocalStorage  # type: ignore
    except Exception:
        LocalStorage = None  # type: ignore

    if LocalStorage and isinstance(storage, LocalStorage):
        src = Path(meta.file_path)
        tmp_path.write_bytes(src.read_bytes())
    else:
        key = meta.file_path
        if key.startswith("s3://"):
            key = "/".join(key.split("/", 3)[3:])
        ok = storage.download_file(key, str(tmp_path))
        if not ok:
            raise RuntimeError(f"Failed to retrieve file for OCR: {meta.file_path}")

    # OCR
    result = ocr.process_document(str(tmp_path))
    tmp_path.unlink(missing_ok=True)

    # Extract
    extracted = simple_extract_fields(result.text or "")

    # Print summary
    out = {
        "file_id": meta.file_id,
        "original_filename": meta.original_filename,
        "document_type": meta.document_type,
        "ocr_engine": result.engine,
        "ocr_confidence": result.confidence,
        "extracted_fields": extracted,
    }
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
