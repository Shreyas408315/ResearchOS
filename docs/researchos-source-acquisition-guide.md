# Acquiring sources for the ResearchOS benchmark

The pre-Phase 5 pilot targets 15 real candidates, 10 human-approved sources, and 30 registered and independently approved questions. The final benchmark still requires 150 independently approved questions. Keep original files, intake records, review packets, and generated reports under the ignored local evaluation directory.

## Discover and verify a publication

1. Start with [Google Scholar](https://scholar.google.com/) in your browser. Search a topic, then narrow by year, venue, or quoted title. Use **Cited by**, **Related articles**, and **All versions** to find alternatives. Capture titles, authors, year, venue, DOI, and useful citation or version notes. Keep the Scholar result or query URL as the discovery URL. Use ordinary manual browsing.
2. Open the publisher or official repository record. Save its URL separately. Compare authors, title, version, year and persistent identifier. Record an arXiv version suffix when using an arXiv copy. Prefer the version whose publication details and permissions you can match to the exact file.
3. Find the official full-text link and record it separately. Read the methods, results, and limitations. Check the first page, final page, and physical page count. A result, abstract, access-denied page, or slide deck without enough evidence stays out of full-text intake.
4. Open the work-specific copyright notice, licence link, or protected permission grant. Record the exact terms, source of the evidence, and scope, including whether the coordinator may send copies and excerpts to independent reviewers. Keep licence attribution and any source exclusions. Use an authorized full-text version when a publisher restricts access.
5. Save one file through its normal public or authorized download link. Complete the intake template. Use a stable candidate ID and preserve publication aliases in the provenance notes. Hashes and page counts are checked from the local original. Respect access restrictions and the publisher’s download terms.

## Where to look

| Channel | What to capture |
| --- | --- |
| [Google Scholar](https://scholar.google.com/) | Search/result URL, citation and related-work clues, versions, publication record, and candidate full-text links. |
| [arXiv](https://arxiv.org/) | AI, ML, NLP, IR, RAG, LLM and agent preprints. Capture DOI when published, arXiv ID with version, and the licence for that version. The arXiv distribution licence alone does not establish redistribution rights for ResearchOS. [Licence guidance](https://info.arxiv.org/help/license/index.html) |
| [ACL Anthology](https://aclanthology.org/) | NLP, IR and LLM papers. Capture the Anthology ID, DOI, official proceedings record, linked PDF, and rights for the applicable publisher and year. [ACL copyright policy](https://aclanthology.org/faq/copyright/) |
| [World Bank Open Knowledge Repository](https://openknowledge.worldbank.org/) | Research reports, economic and technical studies, and policy analysis. Capture the work’s handle, publisher, year, terms, and third-party exclusions. [Repository terms](https://www.worldbank.org/ext/en/legal/terms-conditions/open-knowledge-repository) |
| [Open Government Data Platform India](https://www.data.gov.in/) | For later domains, capture the department, publication or dataset, release date, access link, and applicability of the listed licence. [Government Open Data License](https://data.gov.in/Godl) |
| [WHO publications](https://www.who.int/publications) | For later domains, capture the official record, publication date, full-text edition, and item-specific copyright and reuse restrictions. [WHO copyright and permissions](https://www.who.int/about/policies/publishing/copyright) |

## Record permission for the exact copy

| Classification | Intake action |
| --- | --- |
| `open_license_verified` | Record the licence and authoritative evidence URL. Check conditions for the intended use, version and included material. |
| `public_domain_verified` | Record the authoritative public-domain statement and relevant scope. |
| `permission_obtained` | Record the specific rights granted and a reference where an authorized reviewer can verify them privately. |
| `personal_evaluation_only` | Keep discovery metadata in shared intake. Any private access remains within the applicable terms. |
| `permission_unclear` | Keep discovery metadata and resolve the terms before intake can accept the file or share it. |
| `restricted_or_paywalled` | Keep discovery metadata and look for a separately authorized version or documented permission. |

A classification records the operator’s assessment. Source reviewers separately verify the terms on the exact PDF, inspect the document, and sign their decision in the existing journal. Check the licence again before any release outside the recorded scope.

If a licence question arises after approval, pause use and sharing of that source and any dependent evaluation export while the coordinator verifies the rights. Keep the old signed decisions privately for audit and submit a corrected source revision when verified evidence is available.

## Register and hand off

Use one row per file in a copy of the [source intake template](templates/research-source-intake-template.csv). Separate authors with `|`. Use `ai_ml_nlp` or `rag_llm_agents` as the pilot group. Use plain publication URLs without credentials. If there is no usable original yet, omit the file argument to record a discovery-only candidate. A later correction or original can be attached with `--update` using the same ID. Pass the original again when retaining it in an update. The candidate CSV report is generated from the local registry.

Run from `backend`.

```powershell
function acquire { & ..\.venv\Scripts\python.exe -m app.evaluation.source_acquisition @args }
function review { & ..\.venv\Scripts\python.exe -m app.evaluation.human_review @args }
$intakeRoot = "../.local/retrieval-evaluation/source-acquisition"
$cohort = "../.local/retrieval-evaluation/human-review/cohort-01"
acquire --workspace $intakeRoot register --record $candidateCsv --file $downloadedOriginal
review --workspace $cohort init --version real-cohort-01 --roster $verifiedRoster --acquisition-required
acquire --workspace $intakeRoot draft --cohort $cohort --id $candidateId --actor $submitterId --reviewer $reviewerId --out $sourceDraft
review sign-submission --draft $sourceDraft --key $submitterKey --out $signedSource
review --workspace $cohort append $signedSource
review --workspace $cohort packet --kind source_review --actor $reviewerId --id $candidateId --out $privatePacket
```

Initialize the cohort once after verified enrollment. Keep its root and head fingerprints through the [human-review process](researchos-human-review-process.md). For a candidate already submitted, use `draft --reason` with an explicit revision explanation and give the packet command the new revision number. Intake blocks duplicate file fingerprints, DOIs, arXiv works and original record URLs. Signed source submissions bind the rights record to the original file. Question registration in this cohort requires the current signed-approved real source revisions.

```powershell
acquire --workspace $intakeRoot status --cohort $cohort --prospects $privateProspectCsv --out $newSnapshotDirectory
```

You can omit the prospects file or cohort to view the intake before recruitment. For a cohort with review activity, supply its journal to report actual review and enrollment status. Use a new snapshot directory. Keep the candidate inventory and the signed approval manifest together with their distinct labels. Follow the [recruitment guide](researchos-reviewer-recruitment-guide.md) and [reviewer onboarding](researchos-reviewer-onboarding.md) for human handoff.
