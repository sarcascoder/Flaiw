# Legal Document Annotation Plan & Label Studio Configuration

## Overview

This document outlines the labeling strategy for training ML models on Indian legal documents, specifically for field extraction and tamper detection.

## Labeling Strategy

### Document Types Priority

1. **Sale Deed** (Highest Priority)
   - Target: 5,000-10,000 labeled documents
   - Key fields: Seller name, buyer name, property address, sale amount, registration date, document number

2. **RTC (Record of Rights in Land)** 
   - Target: 3,000-5,000 labeled documents  
   - Key fields: Survey number, subdivision, owner name, area, classification, village

3. **Encumbrance Certificate**
   - Target: 2,000-3,000 labeled documents
   - Key fields: Property details, period from/to, transactions, issuing office

### Annotation Phases

#### Phase 1: Expert Annotation (Weeks 1-4)
- **Volume**: 500-1000 high-quality samples per document type
- **Annotators**: Legal experts familiar with Indian property law
- **Focus**: Establish ground truth and edge cases
- **Quality**: 95%+ accuracy required

#### Phase 2: Crowd Annotation (Weeks 5-12)  
- **Volume**: 3000-8000 samples per document type
- **Annotators**: Trained crowd workers with legal background
- **Quality Control**: 10% expert review, inter-annotator agreement >85%
- **Pre-annotation**: Use Phase 1 trained models for suggestions

#### Phase 3: Active Learning (Ongoing)
- **Volume**: 100-200 samples per week
- **Selection**: Model uncertainty sampling
- **Focus**: Error correction and edge cases

## Label Studio Configuration

### Project Setup

```bash
# Install Label Studio
pip install label-studio

# Start Label Studio server
label-studio start --port 8080

# Import configuration
label-studio import /path/to/label_config.xml
```

### Field Extraction Labels

The following schema defines the annotation structure for legal document field extraction.

#### Sale Deed Fields
- **seller_name**: Person/entity selling the property
- **buyer_name**: Person/entity buying the property  
- **property_address**: Full property address
- **survey_number**: Government survey number
- **sale_amount**: Transaction amount
- **registration_date**: Date of registration
- **document_number**: Official document number
- **stamp_duty**: Stamp duty paid
- **registration_fee**: Registration fee paid

#### RTC Fields
- **survey_number**: Survey number
- **sub_division**: Sub-division if any
- **owner_name**: Current property owner
- **father_husband_name**: Father's/husband's name
- **area**: Area measurement
- **classification**: Land classification
- **village**: Village name
- **taluka**: Taluka/block name
- **district**: District name

#### Encumbrance Certificate Fields
- **property_details**: Property description
- **period_from**: Start date of encumbrance period
- **period_to**: End date of encumbrance period
- **transactions**: List of property transactions
- **issuing_office**: Office that issued the certificate
- **certificate_number**: Certificate number

### Tamper Detection Labels

For forgery/tamper detection, we use binary classification with additional metadata:

- **is_authentic**: Boolean (True/False)
- **tamper_type**: If tampered, type of tampering
  - signature_forge
  - text_modification  
  - image_manipulation
  - stamp_forge
  - date_alteration
- **confidence**: Annotator confidence (1-5 scale)
- **tamper_location**: Bounding box of tampered region

## Quality Control Measures

### Inter-Annotator Agreement
- Minimum 85% agreement required
- Cohen's Kappa score >0.7 for continuous annotation
- Weekly calibration sessions

### Expert Review Process
- 10% random sampling for expert review
- All disagreements resolved through expert consultation
- Monthly quality audits

### Data Validation
- Automatic validation for required fields
- Format checking (dates, amounts, etc.)
- Consistency checks across related fields

## Active Learning Pipeline

### Uncertainty Sampling
```python
# Pseudo-code for uncertainty sampling
def select_uncertain_samples(model, unlabeled_docs, n_samples=100):
    predictions = model.predict_proba(unlabeled_docs)
    uncertainty_scores = calculate_entropy(predictions)
    return unlabeled_docs[uncertainty_scores.argsort()[-n_samples:]]
```

### Model Improvement Metrics
- F1 score per field type
- Overall extraction accuracy
- False positive/negative rates for tamper detection
- Processing time per document

## Annotator Guidelines

### Field Extraction Guidelines

1. **Text Boundaries**: Select complete words/phrases, avoid partial selections
2. **Multiple Instances**: If field appears multiple times, select the primary occurrence
3. **Unclear Text**: Mark as "unclear" if text is illegible but field exists
4. **Missing Fields**: Leave unmarked if field doesn't exist in document
5. **Dates**: Use consistent format (DD/MM/YYYY)
6. **Names**: Include full names with proper titles
7. **Amounts**: Include currency symbols and commas

### Tamper Detection Guidelines

1. **Visual Inspection**: Look for inconsistencies in fonts, spacing, alignment
2. **Signature Analysis**: Check for signature variations, digital artifacts
3. **Stamp Verification**: Verify official stamps and seals
4. **Paper Quality**: Note differences in paper texture, color
5. **Digital Artifacts**: Look for compression artifacts, resolution differences

## Training Data Statistics (Target)

| Document Type | Total Samples | Train | Validation | Test |
|---------------|--------------|-------|------------|------|
| Sale Deed | 10,000 | 7,000 | 1,500 | 1,500 |
| RTC | 5,000 | 3,500 | 750 | 750 |
| Encumbrance | 3,000 | 2,100 | 450 | 450 |
| **Total** | **18,000** | **12,600** | **2,700** | **2,700** |

## State-wise Distribution

| State | Sale Deed | RTC | Encumbrance | Total |
|-------|-----------|-----|-------------|-------|
| Maharashtra | 3,000 | 1,500 | 900 | 5,400 |
| Karnataka | 2,500 | 1,200 | 700 | 4,400 |
| Tamil Nadu | 2,000 | 1,000 | 600 | 3,600 |
| Gujarat | 1,500 | 800 | 500 | 2,800 |
| Others | 1,000 | 500 | 300 | 1,800 |
| **Total** | **10,000** | **5,000** | **3,000** | **18,000** |

## Budget Estimation

### Annotation Costs (USD)
- Expert annotators: $15-25 per hour
- Crowd annotators: $5-10 per hour  
- Estimated time: 2-5 minutes per document
- Total cost: $15,000-30,000 for full dataset

### Infrastructure Costs
- Label Studio hosting: $50-100/month
- Storage for images/PDFs: $100-200/month
- Compute for model training: $500-1000/month

## Timeline

| Phase | Duration | Deliverables |
|-------|----------|--------------|
| Setup | Week 1 | Label Studio configured, guidelines ready |
| Expert Phase | Weeks 2-5 | 1,500 expert-annotated samples |
| Crowd Phase | Weeks 6-13 | 15,000 crowd-annotated samples |
| Model Training | Weeks 14-16 | Initial models trained |
| Active Learning | Ongoing | Continuous improvement |

## Success Metrics

### Extraction Quality
- Field-level F1 score >0.9 for required fields
- Document-level accuracy >0.85
- Processing time <10 seconds per document

### Tamper Detection
- Precision >0.95 (low false positives critical)
- Recall >0.85 (catch most tampered documents)
- Human review rate <20%

This labeling plan provides a comprehensive approach to creating high-quality training data for the Indian legal document verification system.