# Stage B evidence identity and eligibility contract

**Proposed.** Source approval, a successful library index, and eligibility for a given user, run and purpose are separate checks. An approved revision can lack an index. A ready upload can lack approval. Both can be present while a run lacks scope or current rights.

## Exact identity chain

| Link | Canonical fields and check |
| --- | --- |
| Approved source | Journal root fingerprint, source ID, positive source revision, signed submission and approval digests, receipt chain digest and original PDF SHA-256. A DOI, title or filename cannot identify an approved revision. |
| Project document | `owner_user_id`, `project_id`, `document_id`, upload SHA-256 and size. Match verified bytes and live owner under exactly one scoped grant. The Phase 3 document UUID plus PDF SHA-256 represents the logical document revision. Deleting and uploading again yields a new binding even for identical bytes. |
| Current index | Document revision, `ready` state, Gemini Embedding 2, 768 dimensions, and a compared index manifest. An index manifest hashes extractor/chunker recipe, model/dimension, page count and ordered entries `(chunk_uuid, position, physical_page, SHA256(content UTF-8))`. Re-indexing creates a different identity when old chunk UUIDs disappear, including identical text. |
| Chunk and span | Exact scoped chunk UUID, document UUID/hash, physical page (one-based), global position (zero-based), exact content SHA-256 and normalizer version. `span_start` inclusive and `span_end` exclusive count Unicode code points in stored normalized chunk text. Hash the exact sliced UTF-8 bytes as the excerpt digest. Require a nonempty in-bounds slice. |
| Evidence reference | Server-generated UUID scoped by owner/project/run and producing step. Hash versioned canonical identity, span and excerpt digest, source/document, chunk and index identity, approval and permitted-purpose continuity markers. Record the check's observed epoch separately as provenance. Distances and titles are display/search metadata. |
| Claim and citation | Each immutable claim revision links scoped evidence IDs with `supports`, `contradicts` or `context`. The report stores exact claim revision links. Resolve each cited evidence ID by recomputing the chain and expose only its permitted exact excerpt and physical page. No fallback by title, equivalent words or page number. |

[Phase 3 schema](../../backend/app/models/research.py) · [Extraction/chunking](../../backend/app/services/research_pdf.py) · [Index publication](../../backend/app/services/research_processing.py) · [Existing citation checks](../../backend/app/services/research_grounding.py) · [Proposed dependency schema](research-agent-database-schema.md)

## Derive index lineage from existing storage

The current indexer records status, dimensions, model and UUID-bearing chunks, but lacks an immutable generation id or extraction attestation. For Stage B, build a bounded, read-only index-lineage check. Read the scoped original from trusted storage into an immutable local snapshot, verify SHA-256 and size against both journal and document, and run the existing extractor and approved historical chunking recipe on those exact bytes. Compare normalized physical pages with signed extracted pages and ordered output page/position/content with the live rows. Validate index model/dimension and reject malformed vectors with the existing validation rules. Compare row identities/digests under the document and chunk locks before issuing proofs. No PDF parse, model call or other expensive work runs while holding those locks. If a historical recipe is unknown, byte/extraction equality fails, or index metadata and rows disagree, deny evidence from that document with a finite reason. Stage B does not trigger re-indexing or alter Phase 3 ingestion.

Treat verified immutable object access and the existing Phase 3 index writer as trust prerequisites. The check proves approved source-to-chunk text lineage and vector form. It cannot independently attest who produced stored vectors. Out-of-band file changes require detection and denial on verification. A deployment without reliable snapshot identity and writer coordination fails the index gate. Keep an ephemeral proof within one bounded operation. A future durable cache requires separate evidence of need and invalidation parity. [Stage gates](research-agent-stage-b-test-plan.md)

## Resolver and validation contracts

~~~text
bind_scope(authenticated_owner, project, accepted_plan, requested_uses, current_head)
    -> ImmutableRunScope | Denied | Unavailable
eligible_documents(locked_context, run_scope, purpose, index_proofs)
    -> ExactDocumentSet | NoEligibleDocuments | Denied | Unavailable
retrieve_approved(locked_context, run_scope, query_vector, exact_document_set)
    -> CurrentCandidates | NoRelevantPassages | Denied | Unavailable
admit_evidence(locked_context, run_scope, candidate, exact_span)
    -> EvidenceRef | Stale | Denied | Unavailable
validate_dependencies(locked_context, purpose, evidence_ids, claim_revisions)
    -> CurrentProofSet | Stale | Restricted | Unavailable
~~~

The command service binds the live owner, project and originating session ID to a bounded, sorted set of exact source/document/approval identities and allowed purposes with continuity markers. It records the head observed, scope/plan digest and phase. Omitted selection resolves to a bounded current eligible set at admission. Join accepted bindings and the current projection for every operation. The worker or model cannot widen the set via IDs, a query, re-indexing, a newer projection, or a safe skip. Scope changes use the existing authenticated exact challenge and a lawful new plan revision. On a re-index under unchanged source and rights, an authorized revised step may obtain new proofs for fresh chunks. Historical proof IDs remain stale.

Use the existing PostgreSQL vector-only mechanics on the eligible document set **before** cosine ordering and candidate limit. Preserve the existing question input, Gemini Embedding 2 with 768 dimensions, exact cosine, threshold 0.65, candidate limit four times top-k (20 by default), UUID tie break, same-page 0.85 overlap suppression, and top five by default. Reuse equivalent ranking and overlap logic through a Stage B-specific adapter. Empty eligibility skips the query and any future embedding dispatch. A Stage B fixture supplies fixed vectors. A future query embedding with no document text still needs an eligible run and the authorized purpose for sending the objective/query to the recipient. No Phase 4 retrieval experiments enter this path. [Phase 3 defaults](../phase-3-research.md) · [Retained retrieval configuration](../phase-4-final-retrieval-architecture.md)

Only opaque request-local handles from the exact admitted candidate set may occur in typed output. Validate integer span endpoints, exact substring and page against stored proof. Reject invented references, cross-run edges, swapped same-text spans and ambiguous excerpt matching. If a quote-only compatibility layer is needed, resolve it only when there is one exact span in the authorized chunk. Structural validation is required for each supporting edge. An independent support check must also reject unrelated but exact quotes and preserve qualifiers, opposing evidence and context-only edges. Stage B proves that gate with labelled synthetic cases. Live research quality remains unverified.

Use `source_superseded`, `file_hash_mismatch`, `index_not_ready`, `index_not_attested`, `chunk_missing`, `chunk_changed`, `span_mismatch`, `rights_revoked`, `purpose_denied`, `authorization_lost` and `verification_unavailable` as stable internal categories. Cross-scope IDs are indistinguishable from missing objects at the user boundary. Missing credentials or unverifiable authority is operational failure or temporary unavailability. An authorized search with insufficient relevant support may abstain. [Revocation and disclosure](research-agent-stage-b-revocation-model.md)
