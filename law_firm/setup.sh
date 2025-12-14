#!/bin/bash
# Quick setup script for the legal document verification system

set -e

echo "🏛️  Legal Document Verification System - Quick Setup"
echo "=================================================="

# Check if Python is available
if ! command -v python3 &> /dev/null; then
    echo "❌ Python 3 is required but not installed. Please install Python 3.8 or higher."
    exit 1
fi

# Check Python version
PYTHON_VERSION=$(python3 -c 'import sys; print(".".join(map(str, sys.version_info[:2])))')
echo "✅ Python version: $PYTHON_VERSION"

# Create virtual environment if it doesn't exist
if [ ! -d "venv" ]; then
    echo "📦 Creating virtual environment..."
    python3 -m venv venv
    echo "✅ Virtual environment created"
else
    echo "✅ Virtual environment already exists"
fi

# Activate virtual environment
echo "🔄 Activating virtual environment..."
source venv/bin/activate

# Upgrade pip
echo "⬆️  Upgrading pip..."
pip install --upgrade pip

# Install requirements
echo "📚 Installing Python packages..."
pip install -r requirements.txt

# Create necessary directories
echo "📁 Creating directory structure..."
mkdir -p logs
mkdir -p data/raw
mkdir -p data/processed
mkdir -p data/labels
mkdir -p models
mkdir -p config

# Copy example config if config doesn't exist
if [ ! -f "config/config.yaml" ]; then
    echo "⚙️  Copying example configuration..."
    cp config/config.example.yaml config/config.yaml
    echo "✅ Configuration file created at config/config.yaml"
    echo "📝 Please edit config/config.yaml with your settings"
else
    echo "✅ Configuration file already exists"
fi

# Check for Tesseract installation
if command -v tesseract &> /dev/null; then
    TESSERACT_VERSION=$(tesseract --version 2>&1 | head -1)
    echo "✅ Tesseract OCR: $TESSERACT_VERSION"
else
    echo "⚠️  Tesseract OCR not found. Install it for OCR functionality:"
    echo "   macOS: brew install tesseract tesseract-lang"
    echo "   Ubuntu: sudo apt-get install tesseract-ocr tesseract-ocr-eng tesseract-ocr-hin"
fi

# Check for Docker
if command -v docker &> /dev/null; then
    echo "✅ Docker is available"
    if command -v docker-compose &> /dev/null; then
        echo "✅ Docker Compose is available"
        echo "🐳 You can start the full stack with: docker-compose -f docker/docker-compose.yml up -d"
    else
        echo "⚠️  Docker Compose not found. Install it for full stack deployment."
    fi
else
    echo "⚠️  Docker not found. Install it for containerized deployment."
fi

echo ""
echo "🎉 Setup completed successfully!"
echo ""
echo "📋 Next steps:"
echo "1. Edit config/config.yaml with your settings"
echo "2. Add some sample documents to data/raw/"
echo "3. Run document ingestion:"
echo "   python scripts/ingest_documents.py --input-dir data/raw --tenant demo --state maharashtra"
echo "4. Run the processing pipeline:"
echo "   python scripts/run_pipeline.py --input-dir data/raw --batch-id demo_batch"
echo ""
echo "📖 For full documentation, see README.md"
echo "🐳 For Docker deployment, see docker/docker-compose.yml"
echo ""
echo "Happy processing! 🚀"