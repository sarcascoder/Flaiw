#!/usr/bin/env python3
"""
System test script to verify the legal document verification system setup.
"""
import sys
import os
from pathlib import Path
import tempfile
import json

# Add src to path
sys.path.append(str(Path(__file__).parent.parent / "src"))

def test_imports():
    """Test if all required modules can be imported."""
    print("🧪 Testing module imports...")
    
    try:
        from config import config
        print("✅ Config module loaded")
    except Exception as e:
        print(f"❌ Config module failed: {e}")
        return False
    
    try:
        from storage.backends import LocalStorage, create_storage_backend
        print("✅ Storage backend module loaded")
    except Exception as e:
        print(f"❌ Storage backend failed: {e}")
        return False
    
    try:
        from ingestion.document_ingestor import DocumentIngestor, DocumentMetadata
        print("✅ Document ingestor module loaded")
    except Exception as e:
        print(f"❌ Document ingestor failed: {e}")
        return False
    
    return True


def test_local_storage():
    """Test local storage functionality."""
    print("\n💾 Testing local storage...")
    
    try:
        from storage.backends import LocalStorage
        
        # Create temporary storage
        with tempfile.TemporaryDirectory() as temp_dir:
            storage = LocalStorage(temp_dir)
            
            # Create test file
            test_file = Path(temp_dir) / "test_input.txt"
            test_file.write_text("Test document content")
            
            # Upload file
            result = storage.upload_file(str(test_file), "test/uploaded.txt")
            print(f"✅ File uploaded: {result}")
            
            # List objects
            objects = storage.list_objects()
            print(f"✅ Objects found: {objects}")
            
            # Download file
            download_path = Path(temp_dir) / "downloaded.txt"
            success = storage.download_file("test/uploaded.txt", str(download_path))
            
            if success and download_path.exists():
                print("✅ File download successful")
                return True
            else:
                print("❌ File download failed")
                return False
                
    except Exception as e:
        print(f"❌ Local storage test failed: {e}")
        return False


def test_document_ingestor():
    """Test document ingestion functionality."""
    print("\n📄 Testing document ingestion...")
    
    try:
        from storage.backends import LocalStorage
        from ingestion.document_ingestor import DocumentIngestor
        
        with tempfile.TemporaryDirectory() as temp_dir:
            # Setup storage
            storage = LocalStorage(temp_dir)
            ingestor = DocumentIngestor(storage, batch_size=10)
            
            # Create test documents directory
            docs_dir = Path(temp_dir) / "test_docs"
            docs_dir.mkdir()
            
            # Create sample files
            for i in range(3):
                (docs_dir / f"test_doc_{i}.txt").write_text(f"Sample document {i} content")
            
            # Test ingestion
            documents = ingestor.ingest_directory(str(docs_dir), tenant="test", state="test_state")
            
            print(f"✅ Ingested {len(documents)} documents")
            
            # Test statistics
            stats = ingestor.get_ingestion_stats(documents)
            print(f"✅ Statistics generated: {stats['total_files']} files, {stats['total_size_mb']} MB")
            
            return len(documents) == 3
            
    except Exception as e:
        print(f"❌ Document ingestor test failed: {e}")
        return False


def test_configuration():
    """Test configuration loading."""
    print("\n⚙️ Testing configuration...")
    
    try:
        from config import config
        
        # Test config access
        storage_config = config.storage
        print(f"✅ Storage config loaded: {storage_config.get('type', 'unknown')}")
        
        # Test document types
        doc_types = config.document_types
        print(f"✅ Document types loaded: {len(doc_types)} types")
        
        # Test OCR config
        ocr_config = config.ocr
        print(f"✅ OCR config loaded: primary={ocr_config.get('primary_engine', 'unknown')}")
        
        return True
        
    except Exception as e:
        print(f"❌ Configuration test failed: {e}")
        return False


def test_dependencies():
    """Test optional dependencies."""
    print("\n📦 Testing optional dependencies...")
    
    # Test PIL/Pillow
    try:
        from PIL import Image
        print("✅ PIL/Pillow available")
    except ImportError:
        print("⚠️ PIL/Pillow not available (needed for image processing)")
    
    # Test PyPDF2
    try:
        import PyPDF2
        print("✅ PyPDF2 available")
    except ImportError:
        print("⚠️ PyPDF2 not available (needed for PDF processing)")
    
    # Test pytesseract
    try:
        import pytesseract
        print("✅ pytesseract available")
        
        # Test tesseract command
        import subprocess
        result = subprocess.run(['tesseract', '--version'], 
                              capture_output=True, text=True)
        if result.returncode == 0:
            version = result.stdout.split('\n')[0]
            print(f"✅ Tesseract OCR: {version}")
        else:
            print("⚠️ Tesseract command not available")
            
    except ImportError:
        print("⚠️ pytesseract not available (needed for OCR)")
    except Exception as e:
        print(f"⚠️ Tesseract test failed: {e}")
    
    # Test transformers
    try:
        import transformers
        print("✅ Transformers available")
    except ImportError:
        print("⚠️ Transformers not available (needed for ML models)")
    
    return True


def create_sample_data():
    """Create sample data for testing."""
    print("\n📝 Creating sample test data...")
    
    # Create sample documents directory
    sample_dir = Path("data/raw/sample_test")
    sample_dir.mkdir(parents=True, exist_ok=True)
    
    # Create sample text files (simulating documents)
    samples = [
        {
            "filename": "sample_sale_deed.txt",
            "content": """
SALE DEED

This deed is executed between:
Seller: Ram Kumar Singh, S/o Shyam Singh
Buyer: Sita Devi, D/o Mohan Lal

Property Details:
Survey Number: 123/4
Village: Pune
Property Address: Plot No. 15, Sector 12, Pune, Maharashtra

Sale Amount: Rs. 5,00,000/-
Registration Date: 15/03/2024
Document Number: SR/2024/001234
            """
        },
        {
            "filename": "sample_rtc.txt", 
            "content": """
RECORD OF RIGHTS IN LAND (RTC)

Survey Number: 456/7
Sub Division: 2A
Owner Name: Rajesh Patel
Father's Name: Suresh Patel
Area: 2 Acres 15 Guntas
Classification: Agricultural
Village: Nashik
Taluka: Nashik
District: Nashik
            """
        },
        {
            "filename": "sample_encumbrance.txt",
            "content": """
ENCUMBRANCE CERTIFICATE

Property Details: House No. 25, Survey No. 789/1, Bangalore
Period From: 01/01/2020
Period To: 31/12/2023

Transactions:
1. Sale deed dated 15/06/2020 - Rs. 8,00,000
2. Mortgage deed dated 20/09/2021 - Rs. 2,00,000

Issuing Office: Sub Registrar Office, Bangalore
Certificate Number: EC/2024/5678
Issue Date: 10/01/2024
            """
        }
    ]
    
    for sample in samples:
        file_path = sample_dir / sample["filename"]
        file_path.write_text(sample["content"])
        print(f"✅ Created sample: {sample['filename']}")
    
    print(f"✅ Sample data created in {sample_dir}")
    return sample_dir


def main():
    """Run all tests."""
    print("🏛️ Legal Document Verification System - Test Suite")
    print("=" * 60)
    
    tests = [
        ("Module Imports", test_imports),
        ("Configuration", test_configuration), 
        ("Local Storage", test_local_storage),
        ("Document Ingestor", test_document_ingestor),
        ("Dependencies", test_dependencies),
    ]
    
    passed = 0
    total = len(tests)
    
    for test_name, test_func in tests:
        print(f"\n🧪 Running: {test_name}")
        try:
            if test_func():
                passed += 1
                print(f"✅ {test_name}: PASSED")
            else:
                print(f"❌ {test_name}: FAILED")
        except Exception as e:
            print(f"❌ {test_name}: ERROR - {e}")
    
    # Create sample data
    print("\n" + "=" * 60)
    sample_dir = create_sample_data()
    
    # Print summary
    print("\n" + "=" * 60)
    print("📊 TEST SUMMARY")
    print("=" * 60)
    print(f"Tests passed: {passed}/{total}")
    print(f"Success rate: {(passed/total)*100:.1f}%")
    
    if passed == total:
        print("\n🎉 All tests passed! Your system is ready.")
        print("\n📋 Next steps:")
        print(f"1. Test ingestion: python scripts/ingest_documents.py --input-dir {sample_dir}")
        print("2. Run pipeline: python scripts/run_pipeline.py")
        print("3. Check logs: tail -f logs/pipeline.log")
    else:
        print(f"\n⚠️ {total-passed} tests failed. Please check the errors above.")
        
    print("\n🔗 For more help, see PROJECT_STATUS.md")


if __name__ == "__main__":
    main()