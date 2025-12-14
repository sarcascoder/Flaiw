#!/usr/bin/env python3
"""
Document ingestion CLI script for processing and uploading documents.

Usage:
    python scripts/ingest_documents.py --input-dir /path/to/docs --tenant "law_firm_1" --state "maharashtra"
"""
import argparse
import logging
import json
import sys
import time
from pathlib import Path

# Add src to path
sys.path.append(str(Path(__file__).parent.parent / "src"))

from config import config
from security.privacy_guard import configure_offline_transformers, apply_requests_blocking, no_network
from storage.backends import create_storage_backend
from ingestion.document_ingestor import DocumentIngestor


def setup_logging(level: str = "INFO"):
    """Setup logging configuration."""
    Path('logs').mkdir(exist_ok=True)
    logging.basicConfig(
        level=getattr(logging, level.upper()),
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        handlers=[
            logging.StreamHandler(),
            logging.FileHandler('logs/ingestion.log')
        ]
    )
    


def parse_arguments():
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(
        description="Ingest legal documents for verification system"
    )
    
    parser.add_argument(
        "--input-dir",
        required=True,
        help="Directory containing documents to ingest"
    )
    
    parser.add_argument(
        "--tenant",
        help="Tenant/client identifier"
    )
    
    parser.add_argument(
        "--state",
        help="State jurisdiction (e.g., maharashtra, karnataka)"
    )
    
    parser.add_argument(
        "--batch-size",
        type=int,
        default=100,
        help="Number of documents to process in each batch"
    )
    
    parser.add_argument(
        "--output-file",
        help="JSON file to save ingestion results"
    )
    
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help="Logging level"
    )
    
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Perform dry run without uploading files"
    )
    
    return parser.parse_args()


def validate_inputs(args):
    """Validate input arguments."""
    input_path = Path(args.input_dir)
    if not input_path.exists():
        raise FileNotFoundError(f"Input directory not found: {args.input_dir}")
    
    if not input_path.is_dir():
        raise ValueError(f"Input path is not a directory: {args.input_dir}")
    
    # Check if directory has any files
    files = list(input_path.rglob("*"))
    if not any(f.is_file() for f in files):
        raise ValueError(f"No files found in input directory: {args.input_dir}")


def create_mock_storage():
    """Create a mock storage backend for dry runs."""
    class MockStorage:
        def upload_file(self, file_path: str, object_key: str) -> str:
            return f"mock://storage/{object_key}"
        
        def list_objects(self, prefix: str = "") -> list:
            return []
        
        def delete_object(self, object_key: str) -> bool:
            return True
        
        def get_object_url(self, object_key: str) -> str:
            return f"mock://storage/{object_key}"
    
    return MockStorage()


def main():
    """Main ingestion function."""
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

        # Validate inputs
        validate_inputs(args)
        
        logger.info("Starting document ingestion")
        logger.info(f"Input directory: {args.input_dir}")
        logger.info(f"Tenant: {args.tenant}")
        logger.info(f"State: {args.state}")
        logger.info(f"Batch size: {args.batch_size}")
        logger.info(f"Dry run: {args.dry_run}")
        
        # Create storage backend
        if args.dry_run:
            storage_backend = create_mock_storage()
            logger.info("Using mock storage for dry run")
        else:
            storage_config = config.storage
            storage_backend = create_storage_backend(storage_config)
            logger.info(f"Using storage backend: {storage_config.get('type', 'unknown')}")
        
        # Create document ingestor
        ingestor = DocumentIngestor(
            storage_backend=storage_backend,
            batch_size=args.batch_size
        )
        
        # Start ingestion
        start_time = time.time()
        @no_network
        def _exec_ingest():
            return ingestor.ingest_directory(
                input_dir=args.input_dir,
                tenant=args.tenant,
                state=args.state
            )

        documents = _exec_ingest()
        end_time = time.time()
        
        # Generate statistics
        stats = ingestor.get_ingestion_stats(documents)
        
        # Log results
        logger.info(f"Ingestion completed in {end_time - start_time:.2f} seconds")
        logger.info(f"Total documents processed: {stats.get('total_files', 0)}")
        logger.info(f"Total size: {stats.get('total_size_mb', 0)} MB")
        logger.info(f"Document types: {stats.get('document_types', {})}")
        
        # Save results to file if specified
        if args.output_file:
            output_data = {
                'ingestion_summary': stats,
                'documents': [doc.to_dict() for doc in documents],
                'processing_time_seconds': end_time - start_time,
                'arguments': vars(args)
            }
            
            output_path = Path(args.output_file)
            output_path.parent.mkdir(parents=True, exist_ok=True)
            
            with open(output_path, 'w') as f:
                json.dump(output_data, f, indent=2, default=str)
            
            logger.info(f"Results saved to: {args.output_file}")
        
        # Print summary
        print("\n" + "="*60)
        print("INGESTION SUMMARY")
        print("="*60)
        print(f"Total files processed: {stats.get('total_files', 0)}")
        print(f"Total size: {stats.get('total_size_mb', 0)} MB")
        print(f"Average file size: {stats.get('average_file_size_mb', 0)} MB")
        print(f"Processing time: {end_time - start_time:.2f} seconds")
        print("\nDocument types:")
        for doc_type, count in stats.get('document_types', {}).items():
            print(f"  {doc_type}: {count}")
        print("\nStates:")
        for state, count in stats.get('states', {}).items():
            print(f"  {state}: {count}")
        print("="*60)
        
        if args.dry_run:
            print("\nNOTE: This was a dry run - no files were actually uploaded.")
        
    except KeyboardInterrupt:
        logger.info("Ingestion interrupted by user")
        sys.exit(1)
    except Exception as e:
        logger.error(f"Ingestion failed: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()