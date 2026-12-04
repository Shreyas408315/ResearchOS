# ResearchOS human review for the expanded benchmark

The target is 150 independently approved questions grounded in approved real sources. The existing expanded manifests specify that target and contain zero registered sources and questions. The validation sprint’s pilot contains synthetic claim checks. Its manifests, pilot evidence, and reports are retained as the [validation sprint baseline](researchos-retrieval-validation.md).

The workflow is a local CLI in `backend/app/evaluation/human_review`. It uses a separate SQLite journal and original evidence files under the ignored `.local/retrieval-evaluation/human-review/` directory. It starts no server, runs no providers, and uses no application database. The original synthetic corpus keeps its existing evaluator. The new export serves as the verified input for a future evaluation on real material.

## Set up a real review cohort

1. Designate a coordinator to control the journal and source files. Use filesystem permissions and private transfer channels. The journal and source files are accessible to the coordinator and the authorized audit function. Each reviewer receives only their own review packet, decision template, and authorized source originals. Keep packets, decisions, keys, and evidence out of Git.
2. Verify each participant’s real identity and authority out of band. Distinct people must hold the two reviewer assignments. Each participant generates a dedicated passphrase-protected Ed25519 key and sends the public key through the verified channel. Never collect participants’ private keys, reuse a key across accounts, or make the keys available to unattended automation.
3. Prepare a roster JSON array. Each row contains `id` (a unique lowercase slug), `name`, `key` (the first two fields of the participant’s OpenSSH public key), `roles`, `verified_by`, and `verified_at` (ISO 8601 with zone). Roles are `submitter`, `source_reviewer`, `question_reviewer`, and `adjudicator`. An individual may have several roles, subject to the per-item independence rules.
4. Initialize a fresh cohort. The journal pins the SHA-256 of each original dataset and the roster. The intake snapshot created for this milestone has an empty roster. For the first real cohort, initialize a separate subdirectory with the verified roster. Distribute the new root fingerprint through an independently controlled channel before collecting reviews. The cohort roster is fixed. A personnel change or compromised key requires a new cohort and fresh authority verification. Retain the previous journal and history.

Signatures use OpenSSH’s namespaced file-signing feature. They authenticate the enrolled key and protect the exact decision and evidence packet. The coordinator’s enrollment and each reviewer’s custody of their key establish the link to a person. The tool cannot establish the signer’s identity or independence outside that process. [OpenSSH signing and verification](https://man.openbsd.org/ssh-keygen.1)

Run these PowerShell examples from `backend`. Use an OpenSSH version that supports `ssh-keygen -Y sign` and `-Y verify`.

```powershell
function review { & ..\.venv\Scripts\python.exe -m app.evaluation.human_review @args }
$reviewRoot = "../.local/retrieval-evaluation/human-review/cohort-01"
review --workspace $reviewRoot init --version real-cohort-01 --roster $rosterPath
```

## Intake and source approval

Use the original PDF or UTF-8 text file. Retain a trustworthy publication reference or origin, the applicable reuse permission, and any rights-holder or submitter details. Metadata JSON contains `title`, `description`, `provenance`, `reuse_basis`, optional `owner`, `origin` (`real` or `synthetic`), and the assigned source `reviewer` ID. A signed submission records the source ID, submitter and import time. It also pins the file hash, size, type, extraction result, physical PDF page count, and extracted text. Plain text has one logical page. The local extractor supports text-bearing PDFs up to 200 pages and files up to 25 MiB. Scans and failed extractions require corrected evidence before approval. Source files with the same fingerprint keep the same provenance classification.

```powershell
review --workspace $reviewRoot source-draft --actor contributor --id source-01 --file $sourceFile --metadata $sourceMetadata --out $sourceDraft
review sign-submission --draft $sourceDraft --key $contributorKey --out $signedSource
review --workspace $reviewRoot append $signedSource
review --workspace $reviewRoot packet --kind source_review --actor source-reader --id source-01 --out $privateSourcePacket
```

The source reviewer checks the original publication, provenance, authorized reuse, sensitivity, completeness, readability, page references, and useful evidence. A signed source decision records the reviewer, timestamp, comments, checklist, and any rejection or revision reason. The assigned reviewer must differ from the submitter. Only the current explicitly approved real revision is eligible. Known synthetic fixture IDs or page text cannot be registered as real, and even signed synthetic source approvals remain outside the real cohort.

## Questions and revisions

Assign two distinct question reviewers before distributing packets. Keep the original question ID. Use `question-draft` with the same actor, ID, metadata, and output options as `source-draft`. Use `--revision 2 --reason "Explain the correction"` for a new revision. The draft binds the previous revision’s digest. Have the original author sign and append the draft as above. Source revisions follow the same procedure. They invalidate dependent current questions until the new source revision is approved and the revised questions receive fresh review. A disputed question must be adjudicated before revision.

Question metadata contains `text`, `expected_answer`, `facts`, `sources`, `citations`, `category`, `answerability`, `difficulty`, `reviewers`, and optional `absence_reason`. Each reference has an `id` and `revision`. Each citation has a unique `id`, a source reference, a 1-based `page`, and the exact `excerpt`. Each fact has a unique `id`, its `text`, and one or more citation IDs. For an unanswerable question, provide the expected abstention, an explained absence, at least one exact citation establishing the reviewed context, and an empty fact list. Reviewers still judge whether the evidence really fails to answer the question. Categories include direct, multi-page, multi-document, paraphrase, numeric or qualified, ambiguous, conflicting, partial, and unanswerable, plus the existing retrieval labels. The answerability values are `answerable`, `partial`, `unanswerable`, and `ambiguous`. Difficulty is `basic`, `intermediate`, or `advanced`.

```powershell
review --workspace $reviewRoot question-draft --actor contributor --id question-01 --metadata $questionMetadata --out $questionDraft
review sign-submission --draft $questionDraft --key $contributorKey --out $signedQuestion
review --workspace $reviewRoot append $signedQuestion
review --workspace $reviewRoot packet --kind question_review --actor reader-a --id question-01 --out $privatePacketA
review --workspace $reviewRoot packet --kind question_review --actor reader-b --id question-01 --out $privatePacketB
```

Reviewers follow the [reviewer guide](researchos-human-reviewer-guide.md). The coordinator imports signed responses with `append`, which can verify and append several envelopes in a single transaction. Reviewer packets contain neither peer decisions nor free-form machine annotations. Two matching explicit approvals and passing source, citation, page, excerpt, and fact-link checks establish question eligibility. Automated checks establish evidence structure and provenance. Reviewers establish factual meaning and completeness.

The journal marks a question disputed when reviewers disagree on the decision, interpretation, ambiguity, a checklist item, or structured findings. A distinct enrolled adjudicator receives an `adjudication` packet after both originals are recorded. The signed resolution links both original decision hashes, identifies conflict fields, explains the resolution, and approves unchanged content, rejects, or asks for revision. Approval after adjudication requires two original explicit approvals. When a reviewer rejected the current version or requested revision, the adjudicator can reject or return it for correction and fresh independent review.

## Audit and evaluation export

```powershell
review --workspace $reviewRoot report --out $newSnapshotDirectory
review --workspace $reviewRoot verify --manifest $manifestPath --root $savedRoot --head $savedHead
review --workspace $reviewRoot export --manifest $manifestPath --root $savedRoot --head $savedHead --out $evaluationInput
```

Use a new report directory each time. The report counts submitted and real sources, human dispositions, review progress, disputes, structural evidence checks, and eligible questions separately. Question progress uses registered questions as its denominator. The eligibility gate uses 150. A dash is an undefined percentage for an empty denominator. The queue shows IDs and statuses, which permits coordination without showing either independent decision.

Each signed revision or decision has a linked receipt in the append-only journal. Ordinary updates and deletes fail. Replay checks the chain, actor signatures, role assignments, source bytes, and original benchmark hashes. The manifest adds exact source hashes, question revision receipts, approval receipts, and the root and head fingerprints. Preserve the journal, originals, manifest and an independently retained root and head so later edits, truncation, or wholesale replacement can be detected. Verification can reconstruct a historical snapshot at its saved head, even after a new revision. Treat fingerprints copied from a supplied manifest as untrusted until they match independent records.

The evaluator export emits only manifest-eligible real-source rows, with their version, expected facts, and original page references. Pending, rejected, superseded, or disputed items and synthetic fixture receipts are excluded. An export can be partial. Milestone acceptance requires all 150 registered questions to be eligible, backed by independently verified enrollment and review. The intake snapshot has zero enrolled reviewers, approved real sources, and eligible questions. Phase 5 remains open.
