# ResearchOS research agent evaluation plan

**Design only.** The preparation bundle contains 15 candidate sources and 30 traceable drafts, with 0 approved sources, 0 registered questions, and 0 of 150 independently approved questions. The human acceptance gate remains open. This plan defines future evaluation and records no new model or performance results. [Current preparation](../researchos-pre-phase-5-preparation.md) · [Signed review process](../researchos-human-review-process.md)

## Comparison and fixtures

Compare a staged agent run to the existing one-shot grounded question path on paired tasks with the same authorized sources, scope, question wording, model policy, and usage-accounting window wherever possible. Use an approved-scope replay of the current vector-only primitives to isolate orchestration gains from changes in eligible sources. Keep deployed one-shot results and differences in corpus, context, model deployment, or fan-out explicit. For multi-part tasks, predefine how the baseline receives the objective and how all requested subquestions are scored. Add ablations for a one-call pipeline, planner plus retrieval, and critic or discovery when they are individually testable. Report changes in evidence quality alongside additional calls and cost.

| Corpus or fixture | Purpose and release treatment |
| --- | --- |
| Synthetic regression fixtures and fake providers | State and tool invariants, exact citation/page checks, budget and cancellation contracts, authorization, recovery and UI status. A synthetic score cannot stand in for real-paper quality. |
| Existing prepared real-paper drafts | Reviewer intake and protocol calibration after actual approval. The draft bank covers direct, multi-page, multi-document, paraphrase, qualifier, ambiguity, divergence, partial evidence and abstention. Draft labels remain separate from approved truth. |
| Independently reviewed real research tasks | Target 150 approved questions under the existing acceptance process. Include single and multi-document claims, mixed answerability, genuine conflicting accounts and differences explained by study context. Record source rights and known limitations. Use a held-out portion for the final comparison, split by source or project cluster to reduce leakage. |
| Controlled retrieval and workflow failures | Eligible sources deleted or recertified during a run, loss of transport or accounting confirmation, unknown provider usage, partial branch returns, expired human holds, and authorized cancellation at each boundary. |

Version and pin the eligible source manifest, task and claim rubric, source approvals, analytical splits, graph and policy version, scorer version, golden fixtures, model routing policy, known deployment or provider model version, and retrieval setting fingerprint. Record evidence spans, typed outcomes, and relevant receipt IDs with project-protected access. Deterministic fake-provider replay should reproduce transitions, provenance and results. Live evaluation should track variance across bounded repeats and deployment versions, with sensitive data retention and provider uncertainty recorded separately. Live testing requires separate authorization.

## Automated checks

| Layer | Checks and failure interpretation |
| --- | --- |
| State-machine unit tests | Enumerate valid transitions. Assert that a duplicate command returns the same run, joins are deterministic, budgets are reserved before work starts, loops terminate, and expired leases or cancelled runs cannot commit late output. |
| Persistence and resume integration | Run against isolated PostgreSQL. Crash after claim, before and after dispatch intent, after external completion, and before each artifact commit. Verify fence validity, expected idempotency, provider call counts, safe reconciliation, and rejection of replay for ambiguous generation. |
| Scope and permissions | Use fake principals with independent projects and governed test identities. Check nested object reads, events, cache hits, chunk inspection, immutable rights receipts, and before-dispatch and before-publication checks. Check fail-closed behavior under revocation, projection loss, unapproved or synthetic inputs, and policy denial. |
| Grounding and report integrity | Check exact source scope, quote spans, page, version, known referents, allowed IDs and report consistency. Test authentic excerpts attached to unrelated assertions. Structural checks verify provenance. Semantic correctness remains a separately adjudicated measurement. |
| Operational quality | Check hard caps, fair queue dispatch, cancellation latency, backpressure, pending holds, unknown usage, and attempt reconciliation. Check the unaffected one-shot and ingestion entry points against their normal suites. |
| Product behavior | In an isolated mocked browser app, assert plan visibility, proper progress and empty/error states, cancel and resume, evidence inspection, status announcements, keyboard focus in the source drawer, offline reconnection, and responsive layout. Confirm revoked evidence and a cancelled run display the correct available actions. |

Distinguish policy blocks, provider or storage failures, emitted partial results, and evidence-driven abstentions in every report. Count all attempted executions. Keep skipped, denied and unavailable cases visible and provide denominators for per-step metrics.

## Independent human evaluation

1. A verified source reviewer signs the exact real document version and permitted scope. Use only eligible, rights-cleared source versions in final real-paper tasks.
2. Freeze the task, answerability label, evidence scope and gold facts before scoring. Use two distinct independently enrolled reviewers with a blinded assignment for each question. Existing conflict-of-interest, no-self-review, and signature rules apply. Keep the two original decisions and use a separate adjudicator when needed.
3. For agent versus one-shot comparison, randomize output order and hide which system generated each output. Keep the evidence and instructions equivalent. Reviewers mark claim scope, semantic support, page and citation correctness, qualifiers, conflict handling and justified abstention. Keep output scoring separate from original source/question approval. An automated judge may triage or annotate but must not supply an independent human vote.
4. Report independent agreement before adjudication and record its denominator and rubric. Preserve dissent and label unresolved cases. Report paired deltas and uncertainty grouped by source or project cluster and task category. Small or unrepresented slices remain explicitly unverified.

## Measures and denominators

| Measure | Definition and evaluation method |
| --- | --- |
| Research task completion | Share of requested subtasks correctly answered or explicitly and correctly resolved as partial, conflict or insufficient. Measure assignment-level completion and all-subtask completion separately. Exclude only preregistered cases and publish coverage. |
| Source relevance and coverage | Precision of the admitted eligible source set against independently judged relevant candidates and recall for the declared relevant sources or graded passages. Measure rank-based retrieval quality at a predefined cutoff. Keep discovered-but-unadmitted candidates in a separate relevance report. |
| Evidence correctness | Share of claim–evidence edges that a human reviewer judges to semantically support the claim in full context, including values, units, conditional language and interpretation. Report fact coverage against the reference facts. |
| Citation correctness | Verify provenance structurally by owner, project, version, chunk, page, span and quote. Measure matching citation links divided by all emitted links. Report semantic attachment separately, including exact quotes that fail to justify the attached claim. |
| Unsupported claim rate | Unsupported or contradicted factual claims divided by all emitted factual claims, with both counts shown. Preserve partial support as its own class before any binary mapping. A response with no factual claims contributes to the abstention report. |
| Contradiction detection | Precision and recall on independently labelled conflicting claim pairs. Separately count cases with differing datasets, periods, methods or definitions that correctly preserve both qualified findings. Measure handling of unresolved disagreements. |
| Abstention | Report precision and recall of justified evidence-based abstention and the confusion matrix for answerable, partial, conflicting and insufficient cases. Report false abstention on answerable items and unsafe answers on unsupported items. Do not count provider outages as successful abstentions. |
| Agent failure rate | Report `failed`, `cancelled`, and `expired` runs against started runs as separate outcomes. Acknowledge `cancel_requested` separately from finalized cancellation. Report `ambiguous` steps and attempts against their respective denominators, with retry, fallback, phase and cause breakdown. Report clean resumption, duplicate-dispatch prevention, and late publish rejection independently. [State vocabulary](research-agent-state-vocabulary.md) |
| Latency | Measure queue wait, first useful progress, worker active time, time to terminal/report, and cancel acknowledgement. Report percentiles with sample count and concurrency. Show human waiting separately and compare like-for-like baselines. |
| Token usage and cost | Report per-step and run input, output and reasoning tokens where observed, attempts, cache usage, observed charges if supplied, and versioned estimated cost. Break out embeddings, unknown costs and ambiguous dispatches. Pricing remains configuration and estimates are not provider billing. |
| Reproducibility | For deterministic fixtures, compare state/event order, evidence references, decisions and final artifacts to expected replay. For live runs compare semantic coverage and outcome variability under pinned source and configuration snapshots, with provider version and availability recorded. |

## Proposed acceptance gates

- Before considering activation, independently complete the existing human-review milestone, including the 150-question requirement. Require a permitted real-source projection bound to current project versions.
- In offline and staging evaluation, require zero unauthorized reads or publications, accepted fabricated or out-of-scope references, self or automated approvals, replay of an ambiguous generation, and late publication after cancellation. Each invariant needs a passing automated check. Follow the [security model](research-agent-security-model.md).
- Before any live comparison, preregister human quality thresholds relative to the existing baseline and absolute minimum acceptable grounding, contradiction and abstention performance. Agree on latency and cost budgets after measuring the baseline. Require reporting of uncertainty and unmet thresholds. Do not infer acceptance from a green smoke test or an automated-only aggregate.
- Treat provider outages, missing price data, insufficient approved labels, and small test slices as incomplete evidence. If a gate is unresolved, keep Phase 5 on hold and retain the evidence required for a later review.
