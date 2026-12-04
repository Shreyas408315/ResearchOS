# Phase 3 research workspace

The project detail page contains the document library and grounded question form. These features reuse the existing session and project owner checks. Research questions use the existing authenticated generation handler, including its Gemini model routing, deadline, quota reservation, and usage ledger.

## Storage and processing

Compose mounts a named volume at `/var/lib/researchos/documents` for the nonroot backend user. A local backend uses `.local/research-documents` unless `RESEARCH_STORAGE_DIR` is configured. Back up the volume alongside PostgreSQL. The database holds metadata, state, extracted passages, and embeddings. Files use generated project and document IDs and are outside the public frontend tree.

The upload endpoint accepts a raw PDF body and an optional URI-encoded `X-Document-Name`. Type, byte length, and PDF markers are checked before storage. The extractor runs outside the web process with a wall-clock limit and Linux CPU and address-space limits. It reads page text and metadata, preserves page boundaries, and reports corrupted, encrypted, empty, or image-only PDFs as failures. OCR is outside this phase. Limits are 100 documents per project, 200 pages per document, 240,000 extracted characters, and 160 chunks per document.

Identical bytes in the same project reuse the existing document. The background task uses a database claim and stores chunks atomically when the full index is ready. An interrupted task can be retried from the library once its claim expires. There is no separate worker service or automatic retry on restart. Document and project deletion cascade to chunks. The document route removes its PDF, and project deletion cleans up its PDFs after commit. A filesystem failure during project cleanup is logged without personal data. If an administrator performs out-of-band cascading deletes, reconcile the private volume against the database during storage maintenance.

## Embeddings and retrieval

The verified default is stable `gemini-embedding-2` at 768 dimensions. The adapter batches up to eight separate SDK content objects per call, preserving one vector per chunk, with up to two indexing jobs per process. It enforces timeouts and validates the count and shape of the returned vectors. Requests send extracted text to Gemini rather than uploading PDF binaries. An indexing error publishes no partial index. [Gemini embeddings](https://aistudio.google.com/docs/embeddings)

PostgreSQL uses exact pgvector cosine distance restricted to the caller's project, ready documents, and the active embedding model and dimensions. The indexed project/status keys limit the search scope. The retrieval service caps distance and top-k and discards highly overlapping chunks from the same page. An index built with an older model or dimension is excluded and can be rebuilt from the library. SQLite supports offline fixtures without an external provider.

| Setting | Default |
| --- | --- |
| `RESEARCH_EMBEDDING_MODEL` | `gemini-embedding-2` |
| `RESEARCH_EMBEDDING_DIMENSIONS` | `768` |
| `RESEARCH_MAX_UPLOAD_BYTES` | `10485760` |
| `RESEARCH_CHUNK_CHARS`, `RESEARCH_CHUNK_OVERLAP` | `1000`, `120` |
| `RESEARCH_TOP_K`, `RESEARCH_MAX_COSINE_DISTANCE` | `5`, `0.65` |

Cosine distance ranks candidates. The server returns `insufficient_evidence` without calling text generation when there are no indexed documents or no passages pass retrieval. For retrieved passages, one gateway call evaluates all supplied evidence and returns `answered`, `partially_answered`, `conflicting_evidence`, or `insufficient_evidence`. Partial answers list what the passages do not establish. Conflicts show separate cited accounts.

The prompt treats document text as untrusted. Each returned claim must have a short quotation copied from a retrieved passage. The server checks quotations, resolves citation metadata from the database, and inserts the citation markers itself. Citation validation verifies provenance but cannot prove semantic entailment. An invalid response produces a sanitized upstream error. Ambiguous generation timeouts remain terminal and preserve the gateway’s no-retry policy.

The gateway records token usage and calculates an estimate when the serving model, including any fallback, has a pricing entry in `GEMINI_MODEL_OPTIONS`, a configured `AI_PRICING_REVISION`, and sufficient token metadata. A missing rate or incomplete counts leaves `estimated_cost` null. Estimates describe configured rates. [Gemini pricing](https://aistudio.google.com/docs/pricing)

## API

All routes use the authenticated `/api/v1/projects/{project_id}` prefix.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/documents` | List document metadata and processing states |
| POST | `/documents` | Store and queue a PDF, or return the identical existing document |
| GET | `/documents/{document_id}` | Read document metadata and state |
| POST | `/documents/{document_id}/retry` | Retry an eligible failed, interrupted, or outdated index |
| DELETE | `/documents/{document_id}` | Delete a document and its index |
| GET | `/documents/{document_id}/sources/{chunk_id}` | Inspect the exact source passage and its PDF page number |
| POST | `/research/ask` | Retrieve project evidence and request a grounded answer |

Alembic revision `0004_research_library` adds `research_documents` and `research_chunks`. It provisions pgvector on PostgreSQL where the server image supports it. Its downgrade removes the two feature tables and leaves the shared extension installed.
