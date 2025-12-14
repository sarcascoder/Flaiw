"""
Document ingestion module for processing and uploading documents to storage.
"""
import logging
import mimetypes
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from storage.backends import StorageBackend, calculate_file_hash


logger = logging.getLogger(__name__)


@dataclass
class DocumentMetadata:
    """Document metadata structure."""

    file_id: str
    original_filename: str
    file_path: str
    file_size: int
    mime_type: str
    file_hash: str
    upload_timestamp: datetime
    tenant: Optional[str] = None
    state: Optional[str] = None
    document_type: Optional[str] = None
    pages: Optional[int] = None
    language: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "file_id": self.file_id,
            "original_filename": self.original_filename,
            "file_path": self.file_path,
            "file_size": self.file_size,
            "mime_type": self.mime_type,
            "file_hash": self.file_hash,
            "upload_timestamp": self.upload_timestamp.isoformat(),
            "tenant": self.tenant,
            "state": self.state,
            "document_type": self.document_type,
            "pages": self.pages,
            "language": self.language,
        }


class DocumentIngestor:
    """Document ingestion pipeline."""

    def __init__(
        self,
        storage_backend: StorageBackend,
        batch_size: int = 100,
        supported_formats: Optional[List[str]] = None,
    ):
        self.storage = storage_backend
        self.batch_size = batch_size
        self.supported_formats = supported_formats or [
            ".pdf",
            ".jpg",
            ".jpeg",
            ".png",
            ".tiff",
            ".tif",
            ".doc",
            ".docx",
            ".txt",
        ]

    def ingest_directory(
        self, input_dir: str, tenant: Optional[str] = None, state: Optional[str] = None
    ) -> List[DocumentMetadata]:
        """Ingest all supported documents from a directory."""
        input_path = Path(input_dir)
        if not input_path.exists():
            raise FileNotFoundError(f"Input directory not found: {input_dir}")

        documents: List[DocumentMetadata] = []
        file_paths = self._find_supported_files(input_path)

        logger.info(f"Found {len(file_paths)} supported files in {input_dir}")

        # Process files in batches
        for i in range(0, len(file_paths), self.batch_size):
            batch = file_paths[i : i + self.batch_size]
            batch_docs = self._process_batch(batch, tenant, state)
            documents.extend(batch_docs)

            logger.info(
                f"Processed batch {i // self.batch_size + 1}, total documents: {len(documents)}"
            )

        return documents

    def ingest_single_file(
        self,
        file_path: str,
        tenant: Optional[str] = None,
        state: Optional[str] = None,
        document_type: Optional[str] = None,
    ) -> DocumentMetadata:
        """Ingest a single document file."""
        file_path = Path(file_path)
        if not file_path.exists():
            raise FileNotFoundError(f"File not found: {file_path}")

        if not self._is_supported_format(file_path):
            raise ValueError(f"Unsupported file format: {file_path.suffix}")

        return self._process_single_file(file_path, tenant, state, document_type)

    def _find_supported_files(self, directory: Path) -> List[Path]:
        """Find all supported files in directory recursively."""
        files: List[Path] = []
        for file_path in directory.rglob("*"):
            if file_path.is_file() and self._is_supported_format(file_path):
                files.append(file_path)
        return sorted(files)

    def _is_supported_format(self, file_path: Path) -> bool:
        """Check if file format is supported."""
        return file_path.suffix.lower() in self.supported_formats

    def _process_batch(
        self, file_paths: List[Path], tenant: Optional[str], state: Optional[str]
    ) -> List[DocumentMetadata]:
        """Process a batch of files."""
        documents: List[DocumentMetadata] = []
        for file_path in file_paths:
            try:
                doc_metadata = self._process_single_file(file_path, tenant, state)
                documents.append(doc_metadata)
            except Exception as e:
                logger.error(f"Failed to process {file_path}: {e}")
                continue

        return documents

    def _process_single_file(
        self,
        file_path: Path,
        tenant: Optional[str],
        state: Optional[str],
        document_type: Optional[str] = None,
    ) -> DocumentMetadata:
        """Process a single file and upload to storage."""
        # Calculate file metadata
        file_size = file_path.stat().st_size
        mime_type, _ = mimetypes.guess_type(str(file_path))
        file_hash = calculate_file_hash(str(file_path))

        # Generate file ID and storage path
        file_id = self._generate_file_id(file_path, file_hash)
        storage_key = self._generate_storage_key(file_id, tenant, state)

        # Upload to storage
        storage_path = self.storage.upload_file(str(file_path), storage_key)

        # Create metadata
        metadata = DocumentMetadata(
            file_id=file_id,
            original_filename=file_path.name,
            file_path=storage_path,
            file_size=file_size,
            mime_type=mime_type or "application/octet-stream",
            file_hash=file_hash,
            upload_timestamp=datetime.utcnow(),
            tenant=tenant,
            state=state,
            document_type=document_type or self._infer_document_type(file_path),
            pages=self._estimate_pages(file_path),
        )

        logger.debug(f"Processed file: {file_path.name} -> {file_id}")
        return metadata

    def _generate_file_id(self, file_path: Path, file_hash: str) -> str:
        """Generate unique file ID."""
        return f"{file_path.stem}_{file_hash[:8]}"

    def _generate_storage_key(
        self, file_id: str, tenant: Optional[str], state: Optional[str]
    ) -> str:
        """Generate storage key/path for the file."""
        parts: List[str] = ["raw"]

        if tenant:
            parts.append(tenant)
        if state:
            parts.append(state)

        # Add date-based partitioning
        date_str = datetime.utcnow().strftime("%Y/%m/%d")
        parts.append(date_str)
        parts.append(file_id)

        return "/".join(parts)

    def _infer_document_type(self, file_path: Path) -> Optional[str]:
        """Infer document type from filename patterns."""
        name_lower = file_path.name.lower()

        if any(term in name_lower for term in ["deed", "sale", "purchase"]):
            return "sale_deed"
        elif any(term in name_lower for term in ["rtc", "record", "rights"]):
            return "rtc"
        elif any(term in name_lower for term in ["encumbrance", "ec"]):
            return "encumbrance_certificate"
        elif any(term in name_lower for term in ["survey", "settlement"]):
            return "survey_settlement"

        return None

    def _estimate_pages(self, file_path: Path) -> Optional[int]:
        """Estimate number of pages in document."""
        try:
            if file_path.suffix.lower() == ".pdf":
                # Try to get page count from PDF
                import PyPDF2  # type: ignore

                with open(file_path, "rb") as file:
                    pdf_reader = PyPDF2.PdfReader(file)
                    return len(pdf_reader.pages)
            else:
                # For images, assume 1 page
                return 1
        except Exception:
            return None

    def get_ingestion_stats(
        self, documents: List[DocumentMetadata]
    ) -> Dict[str, Any]:
        """Generate ingestion statistics."""
        if not documents:
            return {}

        total_files = len(documents)
        total_size = sum(doc.file_size for doc in documents)

        # Group by document type
        type_counts: Dict[str, int] = {}
        for doc in documents:
            doc_type = doc.document_type or "unknown"
            type_counts[doc_type] = type_counts.get(doc_type, 0) + 1

        # Group by state
        state_counts: Dict[str, int] = {}
        for doc in documents:
            state = doc.state or "unknown"
            state_counts[state] = state_counts.get(state, 0) + 1

        return {
            "total_files": total_files,
            "total_size_bytes": total_size,
            "total_size_mb": round(total_size / (1024 * 1024), 2),
            "document_types": type_counts,
            "states": state_counts,
            "average_file_size_mb": round((total_size / total_files) / (1024 * 1024), 2),
        }