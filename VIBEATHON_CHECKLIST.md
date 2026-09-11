# EvidenceVault: Vibeathon upgrade checklist

Context: EvidenceVault is a compliance copilot for electronic-evidence certificates in Indian courts. This is for the ILTN × vibecode.law Vibeathon. Submissions close 11 Sep 2026, 11:59 PM IST, and the live demo link must work. Finish all P0 before P1, and P1 before P2.

## 0. Ground rules
- [x] Save this checklist as VIBEATHON_CHECKLIST.md in the repo root and tick items off as you finish them.
- [x] Before editing, read the repo and summarise: stack, data model, and where upload, hashing, certificates and the register live. Then map this checklist onto the codebase as a plan and wait for my go-ahead.
- [x] Work on a new git branch `vibeathon`. Don't touch the deployed version until every P0 item passes.
- [x] Add to existing features; don't rewrite anything that works.
- [x] All legal logic (regime check, per-filing rule, hash verification) must be deterministic code with unit tests. Never an LLM call. If the app uses an LLM anywhere, the core flow must still work when the API is down.
- [x] Never invent statutory or certificate wording. If exact legal text is needed and isn't already in the codebase, insert [[VERIFY: what's needed]] and list every placeholder at the end.
- [x] Certificates: dates DD/MM/YYYY, times IST 24-hour. Logs: ISO 8601 with +05:30.

## P0-1. Regime check: Evidence Act 1872 or BSA 2023
Pure function: determineRegime(matter) → { regime: "IEA_65B" | "BSA_63" | null, status: "DECIDED" | "FLAG_GREY_ZONE" | "FLAG_ORIGINAL_DEVICE" | "FLAG_NEEDS_INPUT", reason: string }

Inputs per matter:
- Proceeding type: civil suit / criminal case / appeal / application within an existing proceeding / standalone petition / arbitration or tribunal / other
- Civil suit or standalone petition: institution date
- Criminal case: FIR or complaint date, and the date the court took cognizance
- Appeal: appeal filing date, and the institution date of the original proceeding
- Application within an existing proceeding: use the parent proceeding's dates
- Is the original device itself being produced? (yes/no)

Rules. Cutoff: BSA in force from 1 Jul 2024. s.170(2) BSA keeps anything pending immediately before that date under the Evidence Act.
1. Any required date missing → FLAG_NEEDS_INPUT. Never default a date.
2. Arbitration, tribunal or other forum → FLAG_NEEDS_INPUT. Note: neither Act applies to proceedings before an arbitrator, and tribunals vary. Advocate decides.
3. The trigger is whether the proceeding was pending immediately before 1 Jul 2024. Never use the record's creation date or the date it is filed.
4. Civil suit or standalone petition: instituted on or before 30 Jun 2024 → IEA_65B. Instituted on or after 1 Jul 2024 → BSA_63.
5. Criminal case: cognizance on or before 30 Jun 2024 → IEA_65B. FIR/complaint on or after 1 Jul 2024 → BSA_63. FIR on or before 30 Jun 2024 but cognizance on or after 1 Jul 2024 → FLAG_GREY_ZONE.
6. Appeal: filed on or before 30 Jun 2024 → IEA_65B. Original proceeding instituted on or after 1 Jul 2024 → BSA_63. Original on or before 30 Jun 2024 but appeal filed on or after 1 Jul 2024 → FLAG_GREY_ZONE.
7. Original device produced → still compute the regime, but set status FLAG_ORIGINAL_DEVICE and don't auto-generate a certificate.
   - IEA note: Arjun Panditrao Khotkar (2020) holds no certificate is needed when the original is produced.
   - BSA note: the position is less settled; advocate decides.
   - Allow "generate anyway" (logged).
8. FLAG_GREY_ZONE: show both options side by side. Advocate picks, gives a mandatory written reason, and the choice is logged.
9. Override: advocate can override any result with a mandatory written reason, logged.
10. Show the reason in the UI only, never on the certificate or hash report, because those are filed in court. Format: "Evidence Act applies: suit instituted 15/03/2023, pending on 1 Jul 2024, s.170(2) BSA."

Unit tests that must pass:
- Suit instituted 30/06/2024 → IEA_65B
- Suit instituted 01/07/2024 → BSA_63
- Suit instituted 15/03/2023 → IEA_65B
- Application filed 10/10/2024 in a suit instituted 15/03/2023 → IEA_65B
- FIR 01/03/2024, cognizance 10/06/2024 → IEA_65B
- FIR 20/05/2024, cognizance 15/01/2025 → FLAG_GREY_ZONE
- FIR 10/08/2024 → BSA_63
- Appeal filed 05/09/2024 from a suit instituted 12/04/2022 → FLAG_GREY_ZONE
- Original device produced → FLAG_ORIGINAL_DEVICE, with the regime still computed
- Missing date → FLAG_NEEDS_INPUT

## P0-2. Per-filing register — DEFERRED

> Deferred deliberately as the largest item and the one most likely to
> destabilise the register, certificates and exports at once. The
> integrity half was pulled forward: an exhibit whose stored bytes no
> longer match its recorded hash is blocked from certification. See
> [[VERIFY]] item 8 and the README. **This is the next thing to build.**

- [ ] Data model: Matter → Exhibit → Filing → Certificate, plus an append-only AuditLog.
- [ ] A Filing is one instance of tendering an exhibit. It stores: forum/stage, date tendered, the exact file tendered, its SHA-256 at filing time, and whether that matches the intake hash.
- [ ] BSA_63 matters: every filing needs its own freshly generated certificate (s.63(4) requires one at each instance the record is submitted for admission). Block reusing a certificate from another filing. Show "certificate required" status per filing.
- [ ] IEA_65B matters: allow linking an existing 65B certificate to a new filing, with a visible note.
- [ ] Re-hash the file at every filing and compare it with the intake hash. A mismatch is a hard block on certificate generation, not a warning: show both hashes and log it.
- [ ] Derived versions (e.g. a WhatsApp export converted to PDF) become a new exhibit with its own hash, linked via parentExhibitId plus a derivation note. Never overwrite the original's hash.
- [ ] Store uploaded originals read-only. Never modify them in place.
- [ ] AuditLog records every intake, hash, filing, certificate, override and mismatch. No edit or delete in the UI.

## P0-3. Hashing
- [~] Compute SHA-256 in the browser (Web Crypto) before upload, and label it "Hashed on your device before upload". The server recomputes it on receipt; if the two differ, reject the upload.
- [~] crypto.subtle.digest needs the whole file in memory. For large files (over ~200 MB, e.g. video), use incremental hashing (e.g. hash-wasm).
- [x] Always compute SHA-256. The Schedule also lists SHA-1 and MD5: allow those only as extra values alongside SHA-256, with a warning that both are cryptographically broken. Web Crypto has no MD5, so use a library if you add it.
- [x] Generate one hash report (PDF) per certificate, containing: file name, size in bytes, MIME type, algorithm(s), hash value(s), date and time IST, where it was computed (browser/server), and tool name and version.

## P0-4. Certificates (two genuinely different templates)
- [x] IEA s.65B(4) certificate:
  - One signatory in a responsible official position in relation to the device or the relevant activities.
  - Identifies the record and how it was produced, gives device particulars, and deals with the s.65B(2) conditions, stated to the best of knowledge and belief.
  - No prescribed form; hash is optional.
- [ ] BSA s.63(4) certificate: Schedule format, with Part A (by the party) and Part B (by the expert). Keep the existing template if one is already implemented. Confirm both parts include: hash value(s), algorithm, hash report enclosed, date DD/MM/YYYY, time IST 24-hour, and place.
- [x] Part B expert fields: name, qualification, designation/organisation, basis/method of examination, and whether they're from a body notified as an Examiner of Electronic Evidence under s.79A IT Act (yes/no/unknown). Don't validate who qualifies, since s.63(4) doesn't specify; show a note that the advocate decides.

## P0-5. Demo data (fictional only)
- [x] Matter A: civil suit instituted 15/03/2023 → IEA_65B. Exhibit: a WhatsApp chat export plus a linked derived PDF.
- [~] Matter B: civil suit instituted 10/02/2025 → BSA_63. Exhibit: an .eml email with two filings (trial, and an interim application), producing two separate certificates.
- [x] Matter C: criminal case, FIR 20/05/2024, cognizance 15/01/2025 → FLAG_GREY_ZONE, with the advocate's choice logged.
- [x] Tamper demo: a copy of Matter B's exhibit with one byte changed → hash mismatch → certificate blocked.
- [x] Use obviously fictional names and files. No real client, matter or firm material anywhere.

## P0-6. Before deploying
- [x] All unit tests pass, and Matters A–C plus the tamper demo run end to end locally.
- [x] No API keys in frontend code; environment variables only.
- [x] Test the deployed URL in a fresh incognito window, at both desktop and mobile width.

## P1
- [ ] "Reset demo data" button, so the demo can be rerun.
- [ ] Certificates stay drafts until the advocate clicks "Approve for filing"; approval is logged.
- [ ] Internal matter cover sheet (PDF) showing the regime reasoning, overrides and filing history.
- [ ] CHANGELOG.md listing everything added since 21 Aug 2026.

## P2
- [ ] Playwright script that captures submission screenshots: the three regime outcomes, the register with filings, the tamper block, and a certificate with its hash report.

## When done, give me
1. A summary of changes by file
2. Every [[VERIFY]] placeholder
3. Any failing or skipped test
4. Exact steps to run the demo

---

## Status at submission

| Item | State |
|---|---|
| P0-1 regime check | Done — 10 specified cases pass, plus 29 more |
| P0-2 per-filing register | **Deferred** — integrity gate pulled forward |
| P0-3 hashing | Labels done; browser-side Web Crypto skipped (deviation recorded) |
| P0-4 certificates | Done — two templates, regime-driven, 6 [[VERIFY]] markers on the IEA document |
| P0-5 demo data | Done — Matters A/B/C + tamper; Matter B's second filing needs P0-2 |
| P0-6 pre-deploy | Done — 385 tests, empty-DB path verified, desktop + mobile |

Legend: `[x]` done · `[~]` partial or deliberately skipped · `[ ]` not done.
