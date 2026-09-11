# EvidenceVault BSA

**Electronic Evidence Management & Section 63 Compliance Assistant**

A production-quality legal-tech application for documenting, preserving, and preparing electronic evidence for court proceedings under the **Bharatiya Sakshya Adhiniyam, 2023**.

## Important Disclaimer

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
| Optional AI assist | Anthropic API (`claude-opus-5`) — off unless a key is set |

## Core Workflow

```
Evidence Intake → Evidence Registration → Metadata Extraction → Hash Generation
    ↓
Chain of Custody Documentation → Integrity Verification (re-checkable at any time)
    ↓
Compliance Gap Check → Section 63 Certificate → Part B Narrative (human-approved)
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
9. **Integrity Verification** — Re-check any stored file against its registered hashes, compare a file you have been given, identify an unknown file against the whole vault, or sweep every record at once
10. **Compliance Copilot** — Checks an evidence record against Section 63 and the Schedule, grounding every finding in a named statute or judgment; drafts the Part B expert narrative through a review → approve → finalize workflow that a human must drive
11. **Export Package** — ZIP with original, hash PDF, metadata, CoC, certificate, finalized Part B narrative, ROPA, and manifest
12. **Data Protection** — Record of Processing Activities, retention and legal hold, cross-border transfer register, and DPO contact under the Digital Personal Data Protection Act, 2023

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
│   ├── export_service.py           # ZIP bundle & CSV export
│   ├── verification_service.py     # Re-check files against registered hashes
│   ├── compliance_copilot.py       # Gap check, Part B drafting, draft lifecycle
│   ├── ai_assist.py                # Optional AI rewrite + egress boundary
│   ├── retention_service.py        # Retention clock, legal hold, purge
│   ├── ropa_service.py             # Record of Processing Activities
│   └── demo_service.py             # Deterministic demo case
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

## Configuration

Everything below is optional. Unset, the application runs fully offline
with sensible defaults.

| Variable | Effect |
|---|---|
| `EVIDENCEVAULT_API_KEY` / `ANTHROPIC_API_KEY` | Enables the optional AI assist. Unset = fully offline. |
| `EVIDENCEVAULT_DPO_NAME` | Data Protection Officer name, published in the footer and every ROPA |
| `EVIDENCEVAULT_DPO_EMAIL` | DPO contact email |
| `EVIDENCEVAULT_DPO_ADDRESS` | DPO postal address |
| `EVIDENCEVAULT_GRIEVANCE` | Grievance channel (URL or address) |
| `EVIDENCEVAULT_RETENTION_YEARS` | Retention period from matter closure. Default `8`. |

## Tests

```bash
python -m pytest
```

231 tests. One of them (`tests/test_ai_assist.py`) makes a real outbound
call to the Anthropic API when the `anthropic` package is installed — it
uses an invalid key and relies on the rejection to exercise the fallback
path. Only the redacted payload is sent.

## Database

The application uses SQLite with four core tables:

- **cases** — Legal cases / matters
- **evidence_records** — Uploaded files with integrity data
- **coc_events** — Chain of custody lifecycle events
- **certificate_records** — Section 63 BSA certificates

The database is auto-created on first run.

## Security & Data Protection

### What holds

- All evidence files are stored locally in the `uploads/` directory
- Hash values are computed by Python's `hashlib` — never by a model
- Core operation requires no internet connectivity
- **No evidence file, party name, case number, hash or device identifier
  is ever transmitted anywhere**, under any configuration

### The one thing that leaves the machine

The Compliance Copilot has an **optional** AI assist. It is **off** unless
you install the `anthropic` package *and* set an API key. With it enabled,
one outbound call per draft goes to the Anthropic API (United States).

What crosses the boundary is deliberately narrow: non-identifying
structural facts (file type, size, device type/make/model), a
present/absent map of which statutory fields are filled in — never what
they say — and the compliance findings with the public legal text behind
them. Identifying values are replaced with placeholder tokens and
substituted back locally after the response returns.

That claim is enforced rather than asserted: before any request is made,
the outbound bytes are scanned against the real local values, and the
call is aborted if any of them appears. Every attempt — sent or blocked —
is appended to `data/ai_transmission_log.jsonl` with the exact payload and
its SHA-256, and surfaces as a cross-border transfer register on the Data
Protection page.

Leave the key unset and the application is entirely offline.

### Known gaps

**No per-filing register.** Under s.63(4) a certificate is required at
each instance an electronic record is submitted for admission, so the
correct model is Matter -> Exhibit -> Filing -> Certificate, with every
filing carrying its own re-hash and its own certificate and with reuse
across filings blocked. This build does not have it: certificates attach
to an exhibit, not to an instance of tendering it, and derived exhibits
(a chat export printed to PDF, say) are registered separately rather
than linked to their parent.

It was deferred deliberately. It is the largest item on the list and the
one most likely to destabilise the register, the certificates and the
exports at once, and there was not time to build it properly. The
integrity half was pulled forward, so an exhibit whose stored bytes no
longer match its recorded hash is blocked from certification. **This is
the next thing to build.**

**Hashing is server-side, not browser-side.** SHA-256 is computed with
Python hashlib after upload rather than with Web Crypto before it.
Streamlit transfers the whole file to the server before any application
code runs, so a browser-side digest needs a custom JavaScript component.
Every hash report states where the value was computed.

Two further gaps, both material, both stated in every ROPA the
application generates:

- **No encryption at rest.** Evidence files and the SQLite database sit in
  plaintext on the host filesystem.
- **No authentication.** Anyone with access to the host has access to every
  matter, and read access is not logged. The reviewer, approver and
  finalizer names recorded against Copilot drafts are free text, not
  authenticated identities.

Both are acceptable for a single user on their own machine. **Neither is
acceptable on shared or networked infrastructure**, and they should be
addressed before this application holds live client matters in such an
environment.

### DPDP Act 2023 position

Evidence held here rests on **s. 17(1)(a)–(c)** — processing necessary for
enforcing a legal right or claim, for the functions of a court, and for
the investigation or prosecution of an offence. That exemption is drafted
as Chapter II *except* s. 8(1) and s. 8(5), so **accountability and
security safeguards survive it**.

Consequently, erasure on request is deliberately **not** offered:
destroying material subject to proceedings is spoliation. Retention is
handled instead by a clock that starts when the matter closes, gated
behind a legal hold that must be lifted by a named person for a stated
reason. Destruction leaves a tombstone recording what was destroyed, by
whom and why — with no personal data in it.

Verify the exemption's scope against the gazette text before relying on
it. The Rules were notified 13 November 2025; the bulk of Data Fiduciary
obligations commence 13 May 2027.

## License

This software is provided as-is for legal-tech use. Consult your legal advisor before using generated certificates in court proceedings.
