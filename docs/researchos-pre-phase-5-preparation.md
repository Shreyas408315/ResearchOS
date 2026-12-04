# ResearchOS preparation before Phase 5

The local bundle contains 15 candidate PDFs, 15 unsigned source-review packets, and 30 draft questions. It is an offline preparation snapshot. The signed human-review journal remains the authority for source and question approval. Human approval is still at zero, and the final acceptance target remains 150 approved questions.

The bundle lives at `.local/retrieval-evaluation/pre-phase-5-preparation/`. Its candidate catalogue uses stable IDs and references the five original acquisition files in place. The ten new publication records and their linked full texts are in the same isolated evaluation area. The consolidated catalogue includes printed publication metadata, actual PDF hashes, physical page counts, licence evidence, and the reason each source was selected. Google Scholar remains the first manual discovery step. The new papers were located via official ACL proceedings records when Scholar search pages were unavailable. [ACL copyright policy](https://aclanthology.org/faq/copyright/)

## Reproduce the offline checks

Run from `backend` with the existing ResearchOS Python environment.

```powershell
..\.venv\Scripts\python.exe -m app.evaluation.pre_phase5_preparation ../.local/retrieval-evaluation/pre-phase-5-preparation
..\.venv\Scripts\python.exe -m pytest -q tests/test_pre_phase5_preparation.py tests/test_source_acquisition.py tests/test_human_review.py tests/test_validation_sprint.py
```

The preparation checker reopens originals, recalculates their SHA-256, checks title, authors, year and pagination, and verifies that each excerpt occurs at its recorded offset in the normalized physical PDF page. The evidence matrix uses 1-based PDF page numbers and 0-based character offsets in whitespace-normalized extracted pages. The checks establish traceability. Independent reviewers still decide whether the evidence supports each claim, uncertainty, or abstention.

## Resume after exams

1. Follow the [reviewer recruitment guide](researchos-reviewer-recruitment-guide.md) to enroll real volunteers and verify their public keys. Initialize an acquisition-enabled cohort through the [existing human-review process](researchos-human-review-process.md).
2. Use the preparation packet and exact archived PDF for each candidate. The five earlier candidates are already in the acquisition registry. For a new candidate, give the [source acquisition CLI](researchos-source-acquisition-guide.md) its editable intake record from `sources/intake-records/` and the PDF from the catalogue. Compare the resulting hash before drafting the signed source submission. Assign a separate enrolled source reviewer.
3. After all source revisions required by a draft receive signed approval, prepare its official question submission. Carry over the stable draft ID, question, expected answer, facts, and qualifiers. Translate the draft references into the approved source IDs and exact revision numbers. Match each excerpt to the approved extracted page, preserving any line breaks needed for the journal’s exact excerpt check. Keep `draft_pending_human_review` on the preparation copy.
4. Assign two independent reviewers. Route material disagreements to a separate adjudicator, and send revised items through fresh review. Continue from the pilot toward 150 independently approved questions before final acceptance.
