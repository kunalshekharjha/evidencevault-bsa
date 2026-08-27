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
