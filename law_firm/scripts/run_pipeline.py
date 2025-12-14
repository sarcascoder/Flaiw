#!/usr/bin/env python3
"""
Main processing pipeline script that orchestrates the complete workflow.

Usage:
    python scripts/run_pipeline.py --config config/config.yaml --batch-id batch_001
"""
import argparse
import logging
import json
import sys
import time
from pathlib import Path
from typing import Dict, Any, List

# Add src to path
sys.path.append(str(Path(__file__).parent.parent / "src"))

from config import config
from security.privacy_guard import configure_offline_transformers, apply_requests_blocking, no_network
from storage.backends import create_storage_backend
from ingestion.document_ingestor import DocumentIngestor
from ocr.ocr_processor import create_ocr_processor


def setup_logging(level: str = "INFO"):
    """Setup logging configuration."""
    # Ensure logs directory exists before creating FileHandler
    Path('logs').mkdir(exist_ok=True)
    logging.basicConfig(
        level=getattr(logging, level.upper()),
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        handlers=[
            logging.StreamHandler(),
            logging.FileHandler('logs/pipeline.log')
        ]
    )
    


def parse_arguments():
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(
        description="Run the complete legal document processing pipeline"
    )
    
    parser.add_argument(
        "--config",
        default="config/config.yaml",
        help="Configuration file path"
    )
    
    parser.add_argument(
        "--input-dir",
        help="Input directory containing documents"
    )
    
    parser.add_argument(
        "--batch-id",
        help="Batch identifier for tracking"
    )
    
    parser.add_argument(
        "--tenant",
        help="Tenant/client identifier"
    )
    
    parser.add_argument(
        "--state",
        help="State jurisdiction"
    )
    
    parser.add_argument(
        "--batch-size",
        type=int,
        default=100,
        help="Batch size for processing"
    )
    
    parser.add_argument(
        "--ocr-only",
        action="store_true",
        help="Run OCR processing only"
    )
    
    parser.add_argument(
        "--extraction-only",
        action="store_true",
        help="Run field extraction only"
    )
    
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help="Logging level"
    )
    
    return parser.parse_args()


class PipelineRunner:
    """Main pipeline orchestrator."""
    
    def __init__(self, config_obj):
        self.config = config_obj
        self.logger = logging.getLogger(__name__)
        
        # Initialize components
        self.storage = create_storage_backend(config_obj.storage)
        self.ingestor = DocumentIngestor(self.storage)
        self.ocr_processor = create_ocr_processor(config_obj.ocr)
        
        # Pipeline statistics
        self.stats = {
            'start_time': None,
            'end_time': None,
            'total_files': 0,
            'successful_ingestions': 0,
            'successful_ocr': 0,
            'successful_extractions': 0,
            'errors': []
        }
    
    def run_complete_pipeline(self, input_dir: str, batch_id: str = None,
                            tenant: str = None, state: str = None,
                            batch_size: int = 100) -> Dict[str, Any]:
        """Run the complete processing pipeline."""
        self.stats['start_time'] = time.time()
        self.logger.info(f"Starting complete pipeline for {input_dir}")
        
        try:
            # Step 1: Document Ingestion
            documents = self._run_ingestion(input_dir, tenant, state, batch_size)
            
            # Step 2: OCR Processing
            ocr_results = self._run_ocr_processing(documents)
            
            # Step 3: Field Extraction (placeholder for now)
            extraction_results = self._run_field_extraction(ocr_results)
            
            # Step 4: Store results
            self._store_results(extraction_results, batch_id)
            
            self.stats['end_time'] = time.time()
            self._log_final_stats()
            
            return self.stats
            
        except Exception as e:
            self.logger.error(f"Pipeline failed: {e}")
            self.stats['errors'].append(str(e))
            raise
    
    def _run_ingestion(self, input_dir: str, tenant: str, state: str, 
                      batch_size: int) -> List:
        """Run document ingestion step."""
        self.logger.info("Step 1: Document Ingestion")
        
        documents = self.ingestor.ingest_directory(
            input_dir=input_dir,
            tenant=tenant,
            state=state
        )
        
        self.stats['total_files'] = len(documents)
        self.stats['successful_ingestions'] = len(documents)
        
        self.logger.info(f"Ingested {len(documents)} documents")
        return documents
    
    def _run_ocr_processing(self, documents: List) -> List:
        """Run OCR processing step."""
        self.logger.info("Step 2: OCR Processing")
        
        ocr_results = []
        for i, doc in enumerate(documents):
            try:
                self.logger.debug(f"Processing OCR for document {i+1}/{len(documents)}: {doc.file_id}")
                
                # Resolve local path for OCR processing
                # Preserve original extension to allow engine pass-throughs (e.g., .txt)
                try:
                    suffix = Path(doc.original_filename).suffix
                except Exception:
                    suffix = ""
                local_path = f"/tmp/{doc.file_id}{suffix}"
                try:
                    from storage.backends import LocalStorage  # type: ignore
                except Exception:
                    LocalStorage = None  # type: ignore

                if LocalStorage and isinstance(self.storage, LocalStorage):
                    # Already a local path; copy to temp for consistent handling
                    src_path = Path(doc.file_path)
                    if not src_path.exists():
                        raise Exception(f"Source file not found: {src_path}")
                    Path(local_path).write_bytes(src_path.read_bytes())
                else:
                    # Object storage: compute key and download
                    object_key = doc.file_path
                    # Normalize if s3 url
                    if object_key.startswith("s3://"):
                        object_key = "/".join(object_key.split("/", 3)[3:])
                    success = self.storage.download_file(object_key, local_path)
                    if not success:
                        raise Exception(f"Failed to download file: {doc.file_path}")
                
                # Run OCR
                ocr_result = self.ocr_processor.process_document(local_path)
                
                # Store OCR result
                ocr_data = {
                    'file_id': doc.file_id,
                    'text': ocr_result.text,
                    'confidence': ocr_result.confidence,
                    'engine': ocr_result.engine,
                    'processing_time': ocr_result.processing_time,
                    'document_metadata': doc.to_dict()
                }
                
                ocr_results.append(ocr_data)
                # Count success only if there is meaningful output
                if (ocr_result.text and ocr_result.text.strip()) or (ocr_result.confidence and ocr_result.confidence > 0):
                    self.stats['successful_ocr'] += 1
                else:
                    self.stats['errors'].append(f"Empty OCR result for {doc.file_id}")
                
                # Clean up temp file
                Path(local_path).unlink(missing_ok=True)
                
            except Exception as e:
                error_msg = f"OCR failed for {doc.file_id}: {e}"
                self.logger.error(error_msg)
                self.stats['errors'].append(error_msg)
                continue
        
        self.logger.info(f"OCR completed for {len(ocr_results)} documents")
        return ocr_results
    
    def _run_field_extraction(self, ocr_results: List) -> List:
        """Run field extraction step (placeholder)."""
        self.logger.info("Step 3: Field Extraction")
        
        # Placeholder - in production this would use Donut/LayoutLM
        extraction_results = []
        for ocr_data in ocr_results:
            try:
                # Mock extraction for now
                extracted_fields = self._mock_field_extraction(ocr_data)
                
                extraction_result = {
                    **ocr_data,
                    'extracted_fields': extracted_fields,
                    'extraction_confidence': 0.8  # Mock confidence
                }
                
                extraction_results.append(extraction_result)
                self.stats['successful_extractions'] += 1
                
            except Exception as e:
                error_msg = f"Extraction failed for {ocr_data['file_id']}: {e}"
                self.logger.error(error_msg)
                self.stats['errors'].append(error_msg)
                continue
        
        self.logger.info(f"Field extraction completed for {len(extraction_results)} documents")
        return extraction_results
    
    def _mock_field_extraction(self, ocr_data: Dict) -> Dict:
        """Mock field extraction - replace with actual ML model."""
        text = ocr_data['text'].lower()
        fields = {}
        
        # Simple keyword-based extraction for demo
        if 'sale deed' in text or 'deed' in text:
            if 'seller' in text:
                fields['seller_name'] = "Mock Seller Name"
            if 'buyer' in text or 'purchaser' in text:
                fields['buyer_name'] = "Mock Buyer Name"
            if 'amount' in text or 'price' in text:
                fields['sale_amount'] = "Mock Amount"
        
        elif 'rtc' in text or 'record' in text:
            if 'survey' in text:
                fields['survey_number'] = "Mock Survey Number"
            if 'owner' in text:
                fields['owner_name'] = "Mock Owner Name"
        
        return fields
    
    def _store_results(self, results: List, batch_id: str):
        """Store processing results."""
        self.logger.info("Step 4: Storing Results")
        
        # Store results as JSON files
        output_dir = Path("data/processed") / (batch_id or "default_batch")
        output_dir.mkdir(parents=True, exist_ok=True)
        ocr_text_dir = output_dir / "ocr_text"
        ocr_text_dir.mkdir(parents=True, exist_ok=True)
        privacy_cfg = self.config.get('privacy', {}) if hasattr(self, 'config') else {}
        redact = bool(privacy_cfg.get('redact_pii_in_logs', True))
        
        for result in results:
            file_id = result['file_id']
            output_file = output_dir / f"{file_id}_result.json"
            # Optionally store full OCR text in a separate file and redact in JSON
            full_text = result.get('text') or ""
            if full_text:
                (ocr_text_dir / f"{file_id}.txt").write_text(full_text)
            result_to_store = dict(result)
            if redact and 'text' in result_to_store:
                snippet = (full_text[:200] + "…") if len(full_text) > 200 else full_text
                result_to_store['text'] = snippet
                result_to_store['ocr_text_path'] = str((ocr_text_dir / f"{file_id}.txt").relative_to(output_dir))
            with open(output_file, 'w') as f:
                json.dump(result_to_store, f, indent=2, default=str)
        
        # Store batch summary
        summary_file = output_dir / "batch_summary.json"
        with open(summary_file, 'w') as f:
            json.dump(self.stats, f, indent=2, default=str)
        
        self.logger.info(f"Results stored in {output_dir}")
    
    def _log_final_stats(self):
        """Log final pipeline statistics."""
        duration = self.stats['end_time'] - self.stats['start_time']
        
        self.logger.info("="*60)
        self.logger.info("PIPELINE COMPLETION SUMMARY")
        self.logger.info("="*60)
        self.logger.info(f"Total processing time: {duration:.2f} seconds")
        self.logger.info(f"Total files: {self.stats['total_files']}")
        self.logger.info(f"Successful ingestions: {self.stats['successful_ingestions']}")
        self.logger.info(f"Successful OCR: {self.stats['successful_ocr']}")
        self.logger.info(f"Successful extractions: {self.stats['successful_extractions']}")
        
        if self.stats['errors']:
            self.logger.warning(f"Errors encountered: {len(self.stats['errors'])}")
            for error in self.stats['errors'][:5]:  # Show first 5 errors
                self.logger.warning(f"  - {error}")
        
        # Calculate success rates
        if self.stats['total_files'] > 0:
            ocr_rate = (self.stats['successful_ocr'] / self.stats['total_files']) * 100
            extraction_rate = (self.stats['successful_extractions'] / self.stats['total_files']) * 100
            
            self.logger.info(f"OCR success rate: {ocr_rate:.1f}%")
            self.logger.info(f"Extraction success rate: {extraction_rate:.1f}%")
        
        self.logger.info("="*60)


def main():
    """Main execution function."""
    args = parse_arguments()
    
    # Setup logging
    setup_logging(args.log_level)
    logger = logging.getLogger(__name__)
    
    try:
        # Enforce offline/egress policy if enabled
        privacy_cfg = config.get('privacy', {})
        if privacy_cfg.get('transformers_offline', True):
            configure_offline_transformers()
        if privacy_cfg.get('outbound_network', False) is False:
            apply_requests_blocking()
        # Load configuration
        config_path = Path(args.config)
        if not config_path.exists():
            raise FileNotFoundError(f"Configuration file not found: {args.config}")
        
        # Initialize pipeline runner
        runner = PipelineRunner(config)
        
        # Determine input directory
        input_dir = args.input_dir or config.get('processing.default_input_dir', 'data/raw')
        
        if not Path(input_dir).exists():
            raise FileNotFoundError(f"Input directory not found: {input_dir}")
        
        # Run pipeline
        logger.info(f"Starting pipeline with configuration: {args.config}")
        # Wrap execution to enforce no-network during processing
        @no_network
        def _exec():
            return runner.run_complete_pipeline(
                input_dir=input_dir,
                batch_id=args.batch_id,
                tenant=args.tenant,
                state=args.state,
                batch_size=args.batch_size
            )

        results = _exec()
        
        logger.info("Pipeline completed successfully!")
        
        # Print summary
        print("\n" + "="*60)
        print("PIPELINE RESULTS")
        print("="*60)
        print(f"Total files processed: {results['total_files']}")
        print(f"OCR success: {results['successful_ocr']}")
        print(f"Extraction success: {results['successful_extractions']}")
        print(f"Processing time: {results['end_time'] - results['start_time']:.2f} seconds")
        if results['errors']:
            print(f"Errors: {len(results['errors'])}")
        print("="*60)
        
    except KeyboardInterrupt:
        logger.info("Pipeline interrupted by user")
        sys.exit(1)
    except Exception as e:
        logger.error(f"Pipeline failed: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()