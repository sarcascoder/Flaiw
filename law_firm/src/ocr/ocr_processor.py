"""
OCR processing module with hybrid approach (Tesseract + commercial APIs).
"""
import os
import logging
from pathlib import Path
from typing import Dict, Any, Optional, List, Tuple
from dataclasses import dataclass
from abc import ABC, abstractmethod
import tempfile
import subprocess

logger = logging.getLogger(__name__)


@dataclass
class OCRResult:
    """OCR processing result."""
    text: str
    confidence: float
    language: Optional[str] = None
    bounding_boxes: Optional[List] = None
    processing_time: Optional[float] = None
    engine: Optional[str] = None


class OCREngine(ABC):
    """Abstract base class for OCR engines."""
    
    @abstractmethod
    def extract_text(self, file_path: str) -> OCRResult:
        """Extract text from document."""
        pass


class TesseractOCR(OCREngine):
    """Tesseract OCR engine."""
    
    def __init__(self, languages: str = "eng", 
                 config: str = "--oem 3 --psm 6",
                 dpi: int = 300):
        self.languages = languages
        self.config = config
        self.dpi = dpi
        # Lazy-load pytesseract to allow pass-through for .txt without dependency
        self._pytesseract = None

    def _get_pytesseract(self):
        if self._pytesseract is None:
            try:
                import pytesseract  # type: ignore
                self._pytesseract = pytesseract
            except ImportError:
                raise ImportError("pytesseract is required. Install with: pip install pytesseract")
        return self._pytesseract
    
    def extract_text(self, file_path: str) -> OCRResult:
        """Extract text using Tesseract."""
        import time
        from pathlib import Path

        start_time = time.time()

        try:
            # Fast-path: plain text files require no OCR
            if file_path.lower().endswith('.txt'):
                text = Path(file_path).read_text(encoding='utf-8', errors='ignore')
                processing_time = time.time() - start_time
                return OCRResult(
                    text=text,
                    confidence=1.0,
                    processing_time=processing_time,
                    engine="pass_through"
                )

            # Handle PDF files by converting to images first
            if file_path.lower().endswith('.pdf'):
                text, confidence = self._process_pdf(file_path)
            else:
                # Process image files directly
                text, confidence = self._process_image(file_path)

            processing_time = time.time() - start_time

            return OCRResult(
                text=text,
                confidence=confidence,
                processing_time=processing_time,
                engine="tesseract"
            )

        except Exception as e:
            logger.error(f"Tesseract OCR failed for {file_path}: {e}")
            return OCRResult(text="", confidence=0.0, engine="tesseract")
    
    def _process_image(self, image_path: str) -> Tuple[str, float]:
        """Process a single image file."""
        from PIL import Image
        pytesseract = self._get_pytesseract()

        image = Image.open(image_path)

        # Get text and confidence data
        text = pytesseract.image_to_string(
            image, 
            lang=self.languages,
            config=self.config
        )
        
        # Get confidence scores
        data = pytesseract.image_to_data(
            image,
            lang=self.languages,
            config=self.config,
            output_type=pytesseract.Output.DICT
        )
        
        # Calculate average confidence
        confidences = [int(conf) for conf in data['conf'] if int(conf) > 0]
        avg_confidence = sum(confidences) / len(confidences) if confidences else 0
        
        return text.strip(), avg_confidence / 100.0
    
    def _process_pdf(self, pdf_path: str) -> Tuple[str, float]:
        """Process PDF by converting pages to images."""
        try:
            from pdf2image import convert_from_path
        except ImportError:
            raise ImportError("pdf2image is required for PDF processing. Install with: pip install pdf2image")
        
        # Convert PDF pages to images
        pages = convert_from_path(pdf_path, dpi=self.dpi)
        
        all_text = []
        all_confidences = []
        
        pytesseract = self._get_pytesseract()

        for page_num, page in enumerate(pages):
            try:
                # Process each page
                text = pytesseract.image_to_string(
                    page,
                    lang=self.languages,
                    config=self.config
                )
                
                # Get confidence for this page
                data = pytesseract.image_to_data(
                    page,
                    lang=self.languages,
                    config=self.config,
                    output_type=pytesseract.Output.DICT
                )
                
                confidences = [int(conf) for conf in data['conf'] if int(conf) > 0]
                page_confidence = sum(confidences) / len(confidences) if confidences else 0
                
                if text.strip():
                    all_text.append(text.strip())
                    all_confidences.append(page_confidence)
                    
            except Exception as e:
                logger.warning(f"Failed to process page {page_num} of {pdf_path}: {e}")
                continue
        
        combined_text = '\n\n'.join(all_text)
        avg_confidence = sum(all_confidences) / len(all_confidences) if all_confidences else 0
        
        return combined_text, avg_confidence / 100.0


class DocumentAIOCR(OCREngine):
    """Google Document AI OCR engine."""
    
    def __init__(self, project_id: str, location: str, processor_id: str):
        self.project_id = project_id
        self.location = location
        self.processor_id = processor_id
        
        try:
            from google.cloud import documentai
            self.client = documentai.DocumentProcessorServiceClient()
            self.processor_name = self.client.processor_path(
                project_id, location, processor_id
            )
        except ImportError:
            raise ImportError("google-cloud-documentai is required. Install with: pip install google-cloud-documentai")
    
    def extract_text(self, file_path: str) -> OCRResult:
        """Extract text using Google Document AI."""
        import time
        from google.cloud import documentai
        
        start_time = time.time()
        
        try:
            # Read the file
            with open(file_path, 'rb') as file:
                file_content = file.read()
            
            # Determine mime type
            mime_type = self._get_mime_type(file_path)
            
            # Create the document object
            raw_document = documentai.RawDocument(
                content=file_content,
                mime_type=mime_type
            )
            
            # Configure the process request
            request = documentai.ProcessRequest(
                name=self.processor_name,
                raw_document=raw_document
            )
            
            # Process the document
            result = self.client.process_document(request=request)
            document = result.document
            
            processing_time = time.time() - start_time
            
            # Extract text and confidence
            text = document.text
            confidence = self._calculate_confidence(document)
            
            return OCRResult(
                text=text,
                confidence=confidence,
                processing_time=processing_time,
                engine="document_ai"
            )
            
        except Exception as e:
            logger.error(f"Document AI OCR failed for {file_path}: {e}")
            return OCRResult(text="", confidence=0.0, engine="document_ai")
    
    def _get_mime_type(self, file_path: str) -> str:
        """Get MIME type for file."""
        import mimetypes
        mime_type, _ = mimetypes.guess_type(file_path)
        return mime_type or 'application/octet-stream'
    
    def _calculate_confidence(self, document) -> float:
        """Calculate average confidence from Document AI response."""
        if not hasattr(document, 'pages') or not document.pages:
            return 0.0
        
        total_confidence = 0.0
        total_tokens = 0
        
        for page in document.pages:
            if hasattr(page, 'tokens'):
                for token in page.tokens:
                    if hasattr(token, 'detection_confidence'):
                        total_confidence += token.detection_confidence
                        total_tokens += 1
        
        return total_confidence / total_tokens if total_tokens > 0 else 0.0


class HybridOCRProcessor:
    """Hybrid OCR processor that uses primary and fallback engines."""
    
    def __init__(self, primary_engine: OCREngine, 
                 fallback_engine: Optional[OCREngine] = None,
                 confidence_threshold: float = 0.7):
        self.primary_engine = primary_engine
        self.fallback_engine = fallback_engine
        self.confidence_threshold = confidence_threshold
    
    def process_document(self, file_path: str) -> OCRResult:
        """Process document with hybrid approach."""
        logger.info(f"Processing document: {file_path}")
        
        # Try primary engine first
        result = self.primary_engine.extract_text(file_path)
        
        # Check if we need fallback
        if (self.fallback_engine and 
            result.confidence < self.confidence_threshold):
            
            logger.info(
                f"Primary OCR confidence {result.confidence:.2f} below threshold; checking fallback policy"
            )
            
            # Respect privacy: if fallback engine is None, do not attempt network OCR
            if not self.fallback_engine:
                logger.info("Fallback OCR disabled by privacy settings; keeping primary result")
                return result
            fallback_result = self.fallback_engine.extract_text(file_path)
            
            # Use fallback result if it's better
            if fallback_result.confidence > result.confidence:
                logger.info(f"Using fallback result (confidence: {fallback_result.confidence:.2f})")
                return fallback_result
        
        return result
    
    def batch_process(self, file_paths: List[str]) -> List[OCRResult]:
        """Process multiple documents."""
        results = []
        
        for file_path in file_paths:
            try:
                result = self.process_document(file_path)
                results.append(result)
            except Exception as e:
                logger.error(f"Failed to process {file_path}: {e}")
                results.append(OCRResult(text="", confidence=0.0))
        
        return results


def create_ocr_processor(config: Dict[str, Any]) -> HybridOCRProcessor:
    """Factory function to create OCR processor from configuration."""
    # Create primary engine (Tesseract)
    tesseract_config = config.get('tesseract', {})
    primary_engine = TesseractOCR(
        languages=tesseract_config.get('language', 'eng'),
        config=tesseract_config.get('config', '--oem 3 --psm 6'),
        dpi=tesseract_config.get('dpi', 300)
    )
    
    # Create fallback engine if configured
    fallback_engine = None
    fallback_type = config.get('fallback_engine')
    
    if fallback_type == 'document_ai':
        doc_ai_config = config.get('document_ai', {})
        if all(key in doc_ai_config for key in ['project_id', 'location', 'processor_id']):
            fallback_engine = DocumentAIOCR(
                project_id=doc_ai_config['project_id'],
                location=doc_ai_config['location'],
                processor_id=doc_ai_config['processor_id']
            )
    
    confidence_threshold = config.get('confidence_threshold', 0.7)
    
    return HybridOCRProcessor(
        primary_engine=primary_engine,
        fallback_engine=fallback_engine,
        confidence_threshold=confidence_threshold
    )