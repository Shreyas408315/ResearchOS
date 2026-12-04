from dataclasses import asdict, dataclass, replace
from time import perf_counter

from sqlalchemy import Float, and_, case, func, select, text

from app.evaluation.rerank_candidates import require_isolated
from app.evaluation.retrieval import RankedPassage, stable_id
from app.models import Project, ResearchChunk, ResearchDocument
from app.repositories import projects, research
from app.services.research_pdf import chunk_pages

WARM_REPEATS = 2


@dataclass(frozen=True, slots=True)
class Parameters:
    distance: float
    scan: int
    overlap: float
    top_k: int


def production_parameters(config):
    return Parameters(config.research_max_cosine_distance,
                      config.research_top_k * research.CANDIDATE_MULTIPLIER,
                      research.OVERLAP_THRESHOLD, config.research_top_k)


def variants(baseline):
    singles = {}
    for field, values in (
        ("distance", (.25, .30, .35, .50, .75)), ("scan", (5, 10, 40)),
        ("overlap", (.70, .95)), ("top_k", (3, 8, 10)),
    ):
        for value in values:
            if getattr(baseline, field) != value:
                singles[f"{field}-{value}"] = replace(baseline, **{field: value})
    combinations = {
        "threshold-and-scan": replace(baseline, distance=.30, scan=10),
        "threshold-and-depth": replace(baseline, distance=.30, top_k=8),
    }
    return singles, combinations


def overlap(first, second, threshold):
    if threshold == research.OVERLAP_THRESHOLD:
        return research.overlapping(first, second)
    if first.document_id != second.document_id or first.page != second.page:
        return False
    left, right = (set(hit.content.casefold().split()) for hit in (first, second))
    return len(left & right) / max(1, min(len(left), len(right))) >= threshold


def select_hits(candidates, params):
    eligible = tuple(row for row in candidates if row.distance <= params.distance)[:params.scan]
    selected, pruned = [], []
    for row in eligible:
        if any(overlap(row, existing, params.overlap) for existing in selected):
            pruned.append(row)
            continue
        selected.append(row)
        if len(selected) == params.top_k:
            break
    return tuple(selected), len(eligible), tuple(pruned)


def candidate_statement(config, owner, project, vector, params):
    chunks, docs = ResearchChunk, ResearchDocument
    cosine = chunks.embedding.op("OPERATOR(public.<=>)", return_type=Float())(vector)
    distance = case((func.public.vector_dims(chunks.embedding) == config.research_embedding_dimensions, cosine))
    return (
        select(chunks.id, chunks.document_id, docs.title, chunks.page, chunks.content, distance)
        .join(docs, and_(chunks.project_id == docs.project_id, chunks.document_id == docs.id))
        .join(Project, docs.project_id == Project.id)
        .where(Project.id == project, Project.owner_id == owner, research.current_index(config), distance <= params.distance)
        .order_by(distance, chunks.id)
        .limit(params.scan)
    )


def capture_identity(benchmark, question, known, hits):
    captured = []
    for item in hits:
        key = known.get(item.id)
        row = benchmark.catalog.get(key)
        if (
            row is None or row.scope != question.scope or row.page != item.page or row.text != item.content
            or stable_id(benchmark, "document", row.document) != item.document_id
        ):
            raise ValueError("Candidate provenance does not match its authorized benchmark scope.")
        captured.append(asdict(RankedPassage(key, row.document, row.page, item.distance)))
    return captured


def trial(db, config, benchmark, question, scope, vector, params, known, *, control=False):
    statement = candidate_statement(config, scope.owner, scope.project, vector, params)
    if control:
        started = perf_counter()
        actual = research.retrieve(db, scope.owner, scope.project, vector, config)
        elapsed = (perf_counter() - started) * 1000
    else:
        started = perf_counter()
    candidates = tuple(research.Passage(*row) for row in db.execute(statement))
    ranking, candidate_count, pruned = select_hits(candidates, params)
    if not control:
        elapsed = (perf_counter() - started) * 1000
    elif tuple(actual) != ranking:
        raise ValueError("Tuning query diverges from the production query.")
    return {
        "candidates": capture_identity(benchmark, question, known, candidates),
        "ranking": capture_identity(benchmark, question, known, ranking),
        "candidate_count": candidate_count, "overlap_pruned": [known[row.id] for row in pruned],
    }, elapsed


def run_group(db, config, benchmark, snapshot, scopes, methods):
    require_isolated(db)
    known = {stable_id(benchmark, "passage", key): key for key in benchmark.catalog}
    series = {name: {} for name in methods}
    method_order = tuple(methods)
    first = benchmark.questions[0]
    for name, params in methods.items():
        trial(db, config, benchmark, first, scopes[first.scope], snapshot.queries[first.id], params, known,
              control=name == "production")
    for index, question in enumerate(benchmark.questions):
        scope = scopes[question.scope]
        projects.get_owned(db, scope.owner, scope.project)
        vector = snapshot.queries[question.id]
        for repeat in range(WARM_REPEATS):
            shift = (index + repeat) % len(method_order)
            for name in (*method_order[shift:], *method_order[:shift]):
                result, elapsed = trial(db, config, benchmark, question, scope, vector, methods[name], known,
                                        control=name == "production")
                rows = series[name]
                if question.id not in rows:
                    rows[question.id] = {**result, "samples_ms": []}
                elif result != {key: value for key, value in rows[question.id].items() if key != "samples_ms"}:
                    raise ValueError("Repeated candidates or results changed.")
                rows[question.id]["samples_ms"].append(elapsed)
    return series


def plan_summary(db, statement):
    require_isolated(db)
    compiled = statement.compile(dialect=db.get_bind().dialect, compile_kwargs={"literal_binds": True})
    plan, = db.connection().exec_driver_sql("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + str(compiled)).scalar_one()

    def node(raw):
        fields = ("Node Type", "Relation Name", "Index Name", "Actual Rows", "Actual Loops", "Rows Removed by Filter",
                  "Sort Method", "Sort Space Used", "Peak Memory Usage", "Shared Hit Blocks", "Shared Read Blocks",
                  "Local Hit Blocks", "Local Read Blocks")
        return {**{key: raw[key] for key in fields if key in raw},
                "children": [node(child) for child in raw.get("Plans", [])]}

    return {"planning_ms": plan["Planning Time"], "execution_ms": plan["Execution Time"], "plan": node(plan["Plan"])}


def catalog_indexes(db):
    return [
        {"name": name, "table": table, "method": method}
        for name, table, method in db.execute(text("""
            SELECT idx.relname, tbl.relname, am.amname
            FROM pg_index ix JOIN pg_class tbl ON tbl.oid=ix.indrelid
            JOIN pg_class idx ON idx.oid=ix.indexrelid
            JOIN pg_am am ON idx.relam=am.oid
            JOIN pg_namespace ns ON ns.oid=tbl.relnamespace
            WHERE ns.nspname='public' AND tbl.relname IN ('projects','research_documents','research_chunks')
            ORDER BY tbl.relname,idx.relname
        """))
    ]


def chunk_sensitivity(benchmark, config):
    base_size, base_overlap = config.research_chunk_chars, config.research_chunk_overlap
    layouts = ((base_size, base_overlap), (750, base_overlap), (1500, base_overlap),
               (base_size, 0), (base_size, 200), (160, 32))
    output = []
    for size, overlap_chars in layouts:
        lengths = []
        for document in benchmark.documents:
            pages = [page.text for page in document.pages]
            baseline = chunk_pages(pages, base_size, base_overlap)
            current = chunk_pages(pages, size, overlap_chars)
            lengths.append((len(current), current == baseline))
        exact = all(equal for _, equal in lengths)
        output.append({
            "chunk_chars": size, "overlap_chars": overlap_chars, "chunks": sum(length for length, _ in lengths),
            "documents_with_changed_text_or_boundaries": sum(not equal for _, equal in lengths),
            "saved_vectors_reusable": exact, "production_range": size >= 400,
            "ranking_effect": "identical input" if exact else "NOT VERIFIED",
        })
    return output
