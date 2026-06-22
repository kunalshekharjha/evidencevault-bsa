# EvidenceVault BSA

**Electronic Evidence Management & Section 63 Compliance Assistant**

A production-quality legal-tech application for documenting, preserving, and preparing electronic evidence for court proceedings under the **Bharatiya Sakshya Adhiniyam, 2023**.

## ⚖️ Important Disclaimer

This software is an **evidence documentation and integrity-recording tool**, NOT a forensic validation system. It does **NOT**:

- Claim evidence is authentic
- Claim evidence is admissible
- Claim evidence is verified
- Claim evidence is legally valid

It **only**: calculates hashes, extracts metadata, records evidence information, documents chain of custody, and assists preparation of Section 63 certificates.

## Tech Stack

| Component | Technology |
|---|---|
| Backend | Python 3.10+ |
| Frontend | Streamlit |
| Database | SQLite (via SQLAlchemy ORM) |
| PDF Generation | ReportLab |
| Hashing | hashlib (SHA-256, SHA-1, MD5) |

## Core Workflow

```
Evidence Intake → Evidence Registration → Metadata Extraction → Hash Generation
    ↓
Chain of Custody Documentation → Section 63 Certificate Preparation
    ↓
Evidence Package Export
```

## Modules

1. **Case Management** — Create and manage legal cases
2. **Evidence Intake** — Upload files, compute hashes, extract metadata
3. **Hash Generation** — SHA-256, SHA-1, MD5 with chunk-based processing
4. **Metadata Extraction** — Documents, images (EXIF/GPS), audio, video
5. **Device Information** — BSA Schedule device details (IMEI, UIN, UID, MAC)
6. **Chain of Custody** — Timeline and table views with PDF reports
7. **Section 63 Certificate** — Part A & B with PDF and text export
8. **Evidence Register** — Searchable register with full detail views
9. **Export Package** — ZIP with original, hash PDF, metadata, CoC, certificate, manifest

## Project Structure

```
evidencevault_bsa/
├── app.py                          # Main Streamlit entry point
├── seed_data.py                    # Sample data generator
├── requirements.txt                # Python dependencies
├── README.md
├── .streamlit/
│   └── config.toml                 # Streamlit theme configuration
├── config/
│   └── settings.py                 # Application configuration
├── database/
│   ├── connection.py               # SQLAlchemy engine & session
│   └── models.py                   # ORM models (Case, Evidence, CoC, Certificate)
├── services/
│   ├── case_service.py             # Case CRUD operations
│   ├── evidence_service.py         # Evidence CRUD & search
│   ├── hash_service.py             # Cryptographic hash computation
│   ├── metadata_service.py         # File metadata extraction
│   ├── coc_service.py              # Chain of custody operations
│   ├── certificate_service.py      # Section 63 certificate logic
│   ├── pdf_service.py              # ReportLab PDF generation
│   └── export_service.py           # ZIP bundle & CSV export
├── templates/
│   └── certificate_template.py     # Statutory text constants
├── ui/
│   ├── sidebar.py                  # Navigation sidebar
│   ├── styles.py                   # Custom CSS
│   └── pages/
│       ├── cases.py                # Case management page
│       ├── upload.py               # Evidence intake page
│       ├── evidence_register.py    # Evidence register page
│       ├── chain_of_custody.py     # Chain of custody page
│       ├── certificate.py          # Section 63 certificate page
│       └── export.py               # Export page
├── uploads/                        # Evidence file storage
├── exports/                        # Generated exports
└── data/
    └── evidencevault.db            # SQLite database
```

## Setup & Installation

### Prerequisites
- Python 3.10 or later
- pip

### Install Dependencies

```bash
cd evidencevault_bsa
pip install -r requirements.txt
```

### Seed Sample Data (Optional)

```bash
python seed_data.py
```

### Run the Application

```bash
streamlit run app.py
```

The application will be available at `http://localhost:8501`.

## Database

The application uses SQLite with four core tables:

- **cases** — Legal cases / matters
- **evidence_records** — Uploaded files with integrity data
- **coc_events** — Chain of custody lifecycle events
- **certificate_records** — Section 63 BSA certificates

The database is auto-created on first run.

## Security Considerations

- All evidence files are stored locally in the `uploads/` directory
- Hash values are computed using Python's `hashlib` — no AI-generated hashes
- The application does not require internet connectivity for core operations
- No external APIs are called for evidence processing

## License

This software is provided as-is for legal-tech use. Consult your legal advisor before using generated certificates in court proceedings.
