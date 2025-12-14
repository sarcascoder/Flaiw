"""
Airflow DAG for batch processing 20TB of legal documents.

This DAG orchestrates the complete pipeline:
1. Document ingestion and preprocessing  
2. OCR processing with hybrid approach
3. ML field extraction using Donut/LayoutLM
4. Indexing and storage
5. Quality monitoring and reporting
"""
from datetime import datetime, timedelta
from airflow import DAG
from airflow.operators.python import PythonOperator
from airflow.operators.bash import BashOperator
from airflow.sensors.filesystem import FileSensor
from airflow.providers.postgres.operators.postgres import PostgresOperator
from airflow.providers.postgres.hooks.postgres import PostgresHook
from airflow.models import Variable
import logging
import json
from pathlib import Path


# DAG Configuration
DEFAULT_ARGS = {
    'owner': 'legal-verification-team',
    'depends_on_past': False,
    'start_date': datetime(2024, 1, 1),
    'email_on_failure': True,
    'email_on_retry': False,
    'retries': 2,
    'retry_delay': timedelta(minutes=5),
    'catchup': False
}

# DAG Definition
dag = DAG(
    'legal_document_batch_processing',
    default_args=DEFAULT_ARGS,
    description='Batch processing pipeline for legal documents',
    schedule_interval='@daily',  # Run daily
    max_active_runs=1,
    tags=['legal', 'documents', '20tb', 'batch-processing']
)

# Configuration from Airflow Variables
BATCH_SIZE = int(Variable.get("batch_size", default_var=500))
INPUT_PATH = Variable.get("input_path")
STORAGE_BUCKET = Variable.get("storage_bucket")
POSTGRES_CONN_ID = "legal_docs_postgres"


def get_document_batches(**context) -> list:
    """Discover and create batches of documents to process."""
    import os
    from pathlib import Path
    
    input_dir = Path(INPUT_PATH)
    if not input_dir.exists():
        raise FileNotFoundError(f"Input directory not found: {INPUT_PATH}")
    
    # Find all supported document files
    supported_extensions = ['.pdf', '.jpg', '.jpeg', '.png', '.tiff', '.doc', '.docx']
    all_files = []
    
    for ext in supported_extensions:
        files = list(input_dir.rglob(f"*{ext}"))
        all_files.extend(files)
    
    # Create batches
    batches = []
    for i in range(0, len(all_files), BATCH_SIZE):
        batch_files = all_files[i:i + BATCH_SIZE]
        batch_id = f"batch_{i//BATCH_SIZE + 1:04d}"
        
        batches.append({
            'batch_id': batch_id,
            'files': [str(f) for f in batch_files],
            'file_count': len(batch_files),
            'start_index': i,
            'end_index': min(i + BATCH_SIZE, len(all_files))
        })
    
    logging.info(f"Created {len(batches)} batches from {len(all_files)} files")
    
    # Store batch info for downstream tasks
    context['task_instance'].xcom_push(key='batches', value=batches)
    context['task_instance'].xcom_push(key='total_files', value=len(all_files))
    
    return batches


def process_document_batch(batch_info: dict, **context) -> dict:
    """Process a single batch of documents through the pipeline."""
    import sys
    import time
    from pathlib import Path
    
    # Add source code to path (adjust as needed)
    sys.path.append('/opt/airflow/dags/src')
    
    from config import config
    from storage.backends import create_storage_backend
    from ingestion.document_ingestor import DocumentIngestor
    from ocr.ocr_processor import create_ocr_processor
    
    batch_id = batch_info['batch_id']
    files = batch_info['files']
    
    logging.info(f"Processing batch {batch_id} with {len(files)} files")
    start_time = time.time()
    
    try:
        # Initialize components
        storage_backend = create_storage_backend(config.storage)
        ingestor = DocumentIngestor(storage_backend, batch_size=len(files))
        ocr_processor = create_ocr_processor(config.ocr)
        
        # Step 1: Ingest documents
        logging.info(f"Step 1: Ingesting {len(files)} documents")
        documents = []
        for file_path in files:
            try:
                doc_metadata = ingestor.ingest_single_file(file_path)
                documents.append(doc_metadata)
            except Exception as e:
                logging.error(f"Failed to ingest {file_path}: {e}")
                continue
        
        # Step 2: OCR Processing
        logging.info(f"Step 2: OCR processing {len(documents)} documents")
        ocr_results = []
        for doc in documents:
            try:
                # Download file for OCR processing
                local_path = f"/tmp/{doc.file_id}"
                storage_backend.download_file(doc.file_path.split('/')[-1], local_path)
                
                # Process with OCR
                ocr_result = ocr_processor.process_document(local_path)
                ocr_results.append({
                    'file_id': doc.file_id,
                    'text': ocr_result.text,
                    'confidence': ocr_result.confidence,
                    'engine': ocr_result.engine
                })
                
                # Cleanup temp file
                Path(local_path).unlink(missing_ok=True)
                
            except Exception as e:
                logging.error(f"OCR failed for {doc.file_id}: {e}")
                continue
        
        # Step 3: Store OCR results
        logging.info(f"Step 3: Storing OCR results")
        for result in ocr_results:
            # Store OCR text in object storage
            text_key = f"ocr/{result['file_id']}.txt"
            with open(f"/tmp/{result['file_id']}.txt", 'w') as f:
                f.write(result['text'])
            
            storage_backend.upload_file(f"/tmp/{result['file_id']}.txt", text_key)
            Path(f"/tmp/{result['file_id']}.txt").unlink(missing_ok=True)
        
        processing_time = time.time() - start_time
        
        # Prepare batch results
        batch_results = {
            'batch_id': batch_id,
            'total_files': len(files),
            'successful_ingestions': len(documents),
            'successful_ocr': len(ocr_results),
            'processing_time_seconds': processing_time,
            'average_ocr_confidence': sum(r['confidence'] for r in ocr_results) / len(ocr_results) if ocr_results else 0,
            'ocr_engines_used': list(set(r['engine'] for r in ocr_results))
        }
        
        logging.info(f"Batch {batch_id} completed: {batch_results}")
        return batch_results
        
    except Exception as e:
        logging.error(f"Batch {batch_id} failed: {e}")
        raise


def aggregate_batch_results(**context) -> dict:
    """Aggregate results from all processed batches."""
    task_instances = context['dag_run'].get_task_instances()
    
    total_files = 0
    total_processed = 0
    total_ocr_success = 0
    total_time = 0
    confidence_scores = []
    
    # Collect results from all batch processing tasks
    for ti in task_instances:
        if ti.task_id.startswith('process_batch_'):
            result = ti.xcom_pull()
            if result:
                total_files += result.get('total_files', 0)
                total_processed += result.get('successful_ingestions', 0)
                total_ocr_success += result.get('successful_ocr', 0)
                total_time += result.get('processing_time_seconds', 0)
                
                if result.get('average_ocr_confidence', 0) > 0:
                    confidence_scores.append(result['average_ocr_confidence'])
    
    # Calculate aggregate statistics
    aggregate_stats = {
        'total_files_discovered': total_files,
        'total_files_processed': total_processed,
        'total_ocr_success': total_ocr_success,
        'processing_success_rate': (total_processed / total_files * 100) if total_files > 0 else 0,
        'ocr_success_rate': (total_ocr_success / total_processed * 100) if total_processed > 0 else 0,
        'total_processing_time_hours': total_time / 3600,
        'average_ocr_confidence': sum(confidence_scores) / len(confidence_scores) if confidence_scores else 0,
        'processing_date': datetime.now().isoformat()
    }
    
    logging.info(f"Aggregate results: {aggregate_stats}")
    
    # Store results in database
    postgres_hook = PostgresHook(postgres_conn_id=POSTGRES_CONN_ID)
    
    insert_sql = """
    INSERT INTO batch_processing_results 
    (processing_date, total_files, processed_files, ocr_success, 
     success_rate, ocr_confidence, processing_time_hours)
    VALUES (%(processing_date)s, %(total_files)s, %(processed_files)s, 
            %(ocr_success)s, %(success_rate)s, %(ocr_confidence)s, %(processing_time)s)
    """
    
    postgres_hook.run(insert_sql, parameters={
        'processing_date': aggregate_stats['processing_date'],
        'total_files': aggregate_stats['total_files_discovered'],
        'processed_files': aggregate_stats['total_files_processed'],
        'ocr_success': aggregate_stats['total_ocr_success'],
        'success_rate': aggregate_stats['processing_success_rate'],
        'ocr_confidence': aggregate_stats['average_ocr_confidence'],
        'processing_time': aggregate_stats['total_processing_time_hours']
    })
    
    return aggregate_stats


def generate_processing_report(**context) -> str:
    """Generate a processing report and send notifications."""
    results = context['task_instance'].xcom_pull(task_ids='aggregate_results')
    
    report = f"""
# Legal Document Batch Processing Report
Date: {results['processing_date']}

## Summary Statistics
- Total Files Discovered: {results['total_files_discovered']:,}
- Successfully Processed: {results['total_files_processed']:,}
- OCR Success: {results['total_ocr_success']:,}
- Processing Success Rate: {results['processing_success_rate']:.2f}%
- OCR Success Rate: {results['ocr_success_rate']:.2f}%
- Average OCR Confidence: {results['average_ocr_confidence']:.3f}
- Total Processing Time: {results['total_processing_time_hours']:.2f} hours

## Recommendations
"""
    
    # Add recommendations based on results
    if results['processing_success_rate'] < 90:
        report += "- ⚠️ Processing success rate is below 90%. Review error logs and system resources.\n"
    
    if results['average_ocr_confidence'] < 0.7:
        report += "- ⚠️ Average OCR confidence is low. Consider using fallback OCR engine more frequently.\n"
    
    if results['ocr_success_rate'] < 95:
        report += "- ⚠️ OCR success rate is below 95%. Check document quality and OCR configuration.\n"
    
    if results['processing_success_rate'] >= 95 and results['ocr_success_rate'] >= 95:
        report += "- ✅ Excellent processing performance! Pipeline is running smoothly.\n"
    
    logging.info(f"Generated report:\n{report}")
    
    # Save report to file
    report_path = f"/tmp/processing_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.md"
    with open(report_path, 'w') as f:
        f.write(report)
    
    return report_path


# Task Definitions

# 1. Check input directory
check_input_directory = FileSensor(
    task_id='check_input_directory',
    filepath=INPUT_PATH,
    fs_conn_id='fs_default',
    poke_interval=30,
    timeout=300,
    dag=dag
)

# 2. Create database tables if not exist
create_tables = PostgresOperator(
    task_id='create_tables',
    postgres_conn_id=POSTGRES_CONN_ID,
    sql="""
    CREATE TABLE IF NOT EXISTS batch_processing_results (
        id SERIAL PRIMARY KEY,
        processing_date TIMESTAMP,
        total_files INTEGER,
        processed_files INTEGER,
        ocr_success INTEGER,
        success_rate FLOAT,
        ocr_confidence FLOAT,
        processing_time_hours FLOAT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    
    CREATE INDEX IF NOT EXISTS idx_processing_date 
    ON batch_processing_results(processing_date);
    """,
    dag=dag
)

# 3. Discover and create batches
discover_batches = PythonOperator(
    task_id='discover_batches',
    python_callable=get_document_batches,
    dag=dag
)

# 4. Process batches (dynamic task generation would be better in production)
# For now, we'll create a few batch processing tasks
batch_tasks = []
for i in range(10):  # Adjust based on expected number of batches
    task = PythonOperator(
        task_id=f'process_batch_{i:03d}',
        python_callable=process_document_batch,
        op_args=[f"{{{{ ti.xcom_pull(task_ids='discover_batches', key='batches')[{i}] if {i} < len(ti.xcom_pull(task_ids='discover_batches', key='batches') or []) else {{}} }}}}"],
        dag=dag
    )
    batch_tasks.append(task)

# 5. Aggregate results
aggregate_results = PythonOperator(
    task_id='aggregate_results',
    python_callable=aggregate_batch_results,
    dag=dag
)

# 6. Generate report
generate_report = PythonOperator(
    task_id='generate_report',
    python_callable=generate_processing_report,
    dag=dag
)

# 7. Cleanup temporary files
cleanup_temp_files = BashOperator(
    task_id='cleanup_temp_files',
    bash_command='find /tmp -name "*.pdf" -o -name "*.txt" -mtime +1 -delete',
    dag=dag
)

# Task Dependencies
check_input_directory >> create_tables >> discover_batches

# All batch tasks depend on discover_batches
for task in batch_tasks:
    discover_batches >> task
    task >> aggregate_results

# Final steps
aggregate_results >> generate_report >> cleanup_temp_files