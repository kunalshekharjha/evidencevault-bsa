"""
EvidenceVault BSA — Certificate Template Constants.

Contains the statutory text and formatting strings used
when generating Section 63 BSA certificates.
"""

# ──────────────────────────────────────────────
# Statutory References
# ──────────────────────────────────────────────

SECTION_63_TITLE = (
    "Certificate under Section 63 of the "
    "Bharatiya Sakshya Adhiniyam, 2023"
)

SECTION_63_SUBTITLE = (
    "For Admissibility of Electronic Records as Evidence"
)

# ──────────────────────────────────────────────
# Part A — Declaration by the Party
# ──────────────────────────────────────────────

PART_A_HEADER = "PART A — Declaration by the Party"

PART_A_PREAMBLE = (
    "I, {certifier_name}, S/o / D/o / W/o {certifier_parentage}, "
    "residing at / employed at {certifier_address}, do hereby certify "
    "the following in respect of the electronic record produced herewith:"
)

DECLARATION_LAWFUL_CONTROL = (
    "The aforesaid computer / device was under my lawful control "
    "and/or the control of the organisation I represent at all "
    "material times."
)

DECLARATION_PROPER_WORKING = (
    "The said computer / device was operating properly and, if not, "
    "any defect or malfunction of the computer / device did not "
    "affect the electronic record or its accuracy."
)

DECLARATION_ORDINARY_COURSE = (
    "The information contained in the electronic record was fed "
    "into the computer / device in the ordinary course of the "
    "activities of the person / organisation having lawful control "
    "over the use of that computer / device."
)

HASH_VALUE_NOTE = (
    "The HASH value of the electronic record is as specified below. "
    "A Hash Report is enclosed herewith."
)

# ──────────────────────────────────────────────
# Part B — Expert Verification
# ──────────────────────────────────────────────

PART_B_HEADER = "PART B — Verification by Expert"

PART_B_PREAMBLE = (
    "I, {expert_name}, S/o / D/o {expert_parentage}, "
    "residing at / employed at {expert_address}, having examined "
    "the electronic record described in Part A above, do hereby "
    "certify the following:"
)

PART_B_NOT_FILLED = (
    "PART B IS UNSIGNED — THIS CERTIFICATE IS INCOMPLETE UNDER "
    "SECTION 63(4)(c) BSA 2023. That provision requires the certificate "
    "to be signed by a person in charge of the computer or communication "
    "device or the management of the relevant activities (whichever is "
    "appropriate) AND an expert. A Part A-only certificate follows the "
    "repealed Section 65B(4) single-signatory pattern and is liable to "
    "be held defective. Part B must be completed and signed by a "
    "qualified expert before this certificate is relied upon."
)

# Shown wherever a Part A-only certificate is surfaced or exported.
PART_B_INCOMPLETE_BANNER = "INCOMPLETE — PART B UNSIGNED (s. 63(4)(c) BSA)"

# ──────────────────────────────────────────────
# Device Types
# ──────────────────────────────────────────────

DEVICE_TYPE_OPTIONS = [
    "Computer / Storage Media",
    "Mobile Device",
    "DVR / CCTV",
    "Flash Drive / Pen Drive",
    "CD / DVD",
    "Server",
    "Cloud Storage",
    "Other",
]


# ══════════════════════════════════════════════════════════════
# IEA s.65B(4) CERTIFICATE — Indian Evidence Act, 1872
# ══════════════════════════════════════════════════════════════
# For matters that were pending immediately before 1 July 2024 and so
# remain under the Evidence Act by force of s.170(2) BSA.
#
# UNCONFIRMED WORDING
# ───────────────────
# s.65B(4) prescribes no form of certificate, and the statutory text of
# the s.65B(2) conditions has NOT been supplied to this project. Rather
# than paraphrase a repealed-for-new-matters provision from memory — which
# would put invented words in an advocate's mouth on a document filed in
# court — every place that needs the statutory language carries a
# [[VERIFY]] marker.
#
# Those markers are rendered ON THE FACE of the generated certificate, not
# collected in a developer report. A placeholder an advocate cannot see is
# a placeholder an advocate can file by accident.

IEA_SECTION_65B_TITLE = (
    "Certificate under Section 65B(4) of the "
    "Indian Evidence Act, 1872"
)

IEA_SECTION_65B_SUBTITLE = (
    "In respect of a computer output tendered as evidence"
)

# Shown at the top of every generated IEA certificate while any
# [[VERIFY]] marker remains in it.
IEA_UNVERIFIED_BANNER = (
    "DRAFT — CONTAINS UNCONFIRMED STATUTORY WORDING. "
    "This certificate contains [[VERIFY]] markers where the text of the "
    "Indian Evidence Act, 1872 is required and has not been confirmed "
    "against the bare Act. Do not file this document until every marker "
    "has been replaced with the correct statutory language by a qualified "
    "legal professional."
)

IEA_PART_A_HEADER = "Declaration by the person occupying a responsible position"

# Structural scaffolding, not statutory text: s.65B(4) prescribes no form.
IEA_PREAMBLE = (
    "I, {certifier_name}, S/o / D/o / W/o {certifier_parentage}, "
    "residing at / employed at {certifier_address}, do hereby state as "
    "follows in respect of the computer output described below."
)

IEA_RESPONSIBLE_POSITION = (
    "I occupy a responsible official position in relation to the "
    "operation of the device concerned / the management of the relevant "
    "activities, as recorded below."
)

# ── The s.65B(2) conditions ──
# Four conditions are set out in s.65B(2). Their statutory wording has not
# been supplied, so each is a marker rather than a paraphrase.
IEA_CONDITIONS_HEADER = (
    "Conditions under Section 65B(2), stated to the best of my knowledge "
    "and belief"
)

IEA_CONDITION_PLACEHOLDERS = (
    "[[VERIFY: exact statutory wording of the first condition in "
    "s.65B(2) Indian Evidence Act 1872 — regular use of the computer to "
    "store or process information for activities regularly carried on]]",
    "[[VERIFY: exact statutory wording of the second condition in "
    "s.65B(2) — information of the kind contained in the electronic "
    "record being regularly fed into the computer in the ordinary course "
    "of those activities]]",
    "[[VERIFY: exact statutory wording of the third condition in "
    "s.65B(2) — the computer operating properly throughout the material "
    "part of the period, and the effect of any operational defect]]",
    "[[VERIFY: exact statutory wording of the fourth condition in "
    "s.65B(2) — the information reproduced being derived from information "
    "fed into the computer in the ordinary course of those activities]]",
)

IEA_IDENTIFICATION_HEADER = "Identification of the electronic record"

IEA_MANNER_OF_PRODUCTION = (
    "[[VERIFY: wording required by s.65B(4) for identifying the "
    "electronic record and describing the manner in which it was "
    "produced]]"
)

IEA_DEVICE_PARTICULARS_HEADER = "Particulars of the device"

IEA_BEST_KNOWLEDGE = (
    "[[VERIFY: the statement required by s.65B(4) that the certificate is "
    "given to the best of the knowledge and belief of the person stating "
    "it]]"
)

# s.65B(4) requires ONE signatory. This is the substantive difference
# from s.63(4)(c) BSA, which requires the person in charge AND an expert.
IEA_SIGNATORY_NOTE = (
    "Section 65B(4) of the Indian Evidence Act, 1872 requires this "
    "certificate to be signed by one person occupying a responsible "
    "official position in relation to the operation of the relevant "
    "device or the management of the relevant activities. It does not "
    "require a second signature by an expert. That requirement is "
    "introduced by s.63(4)(c) of the Bharatiya Sakshya Adhiniyam, 2023, "
    "which governs proceedings instituted on or after 1 July 2024."
)

# The hash is best practice under the Evidence Act, not a requirement.
IEA_HASH_NOTE = (
    "The hash value(s) of the electronic record are set out below and a "
    "Hash Report is enclosed. Section 65B does not require a hash value; "
    "it is recorded here as evidence of integrity."
)

# Every marker that can appear in a generated IEA certificate, so the
# document and any report can be checked against one list.
IEA_VERIFY_MARKERS = (
    IEA_CONDITION_PLACEHOLDERS
    + (IEA_MANNER_OF_PRODUCTION, IEA_BEST_KNOWLEDGE)
)


# ══════════════════════════════════════════════════════════════
# RECORDED DEVIATIONS
# ══════════════════════════════════════════════════════════════
# Places where this build knowingly departs from the specification, so
# they can be stated rather than discovered.

DEVIATION_BROWSER_HASHING = (
    "[[VERIFY: P0-3 specifies SHA-256 computed in the browser via Web "
    "Crypto before upload, with the server recomputing and rejecting a "
    "mismatch. This build computes server-side with Python hashlib "
    "instead. Streamlit transfers the whole file to the server before any "
    "application code runs, so browser-side hashing would require a "
    "custom JavaScript component; that was judged not worth the risk in "
    "the time available. Every hash report states where the value was "
    "computed. Confirm this deviation is acceptable, or schedule the "
    "custom component.]]"
)

DEVIATION_PER_FILING_REGISTER = (
    "[[VERIFY: P0-2 (per-filing register) is deferred in full. Under "
    "s.63(4) a certificate is required at each instance the record is "
    "submitted for admission, so a Filing entity — with its own "
    "re-hash, its own certificate, and a block on reusing one across "
    "filings — is the architecturally correct model and is the next "
    "thing to build. This build has no Filing entity: certificates "
    "attach to an exhibit, not to an instance of tendering it. The "
    "integrity half was pulled forward, so a tampered exhibit is blocked "
    "from certification; the register itself is not present.]]"
)

ALL_DEVIATIONS = (
    DEVIATION_BROWSER_HASHING,
    DEVIATION_PER_FILING_REGISTER,
)
