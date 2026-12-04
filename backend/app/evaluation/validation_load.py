"""Measure exact scoped SQL under a bounded, synthetic multi-tenant load."""

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Lock
from time import perf_counter
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import event, text
from sqlalchemy.exc import TimeoutError as PoolTimeout
from sqlalchemy.orm import Session

from app.evaluation.validation_lab import migrate_lab, temporary_lab

TIERS = (32, 192, 768)
TENANTS = 4
CHUNKS_PER_DOCUMENT = 8
LEVELS = (1, 5, 10, 25)
REQUESTS = 100


def stable(key):
    return uuid5(NAMESPACE_URL, "researchos-private-load/"+key)


def stats(times):
    from math import ceil
    from statistics import median

    if not times:
        return None
    values = sorted(times)
    return {
        "n": len(values), "p50": median(values), "p95": values[ceil(.95*len(values))-1],
        "p99": values[ceil(.99*len(values))-1] if len(values) >= 100 else None, "max": values[-1],
    }


def initialize(engine, vectors):
    from app.models import Project, User

    identities = [(stable(f"owner-{index}"), stable(f"project-{index}")) for index in range(TENANTS)]
    with Session(engine) as db:
        for index, (owner, _) in enumerate(identities):
            db.add(User(id=owner, email=f"load-{index}@example.org", full_name="Load fixture",
                        hashed_password="synthetic-account-cannot-log-in"))
        db.flush()
        for index, (owner, project) in enumerate(identities):
            db.add(Project(id=project, owner_id=owner, name=f"Isolated load project {index}"))
        db.commit()
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE sprint_vectors (slot integer PRIMARY KEY, embedding vector NOT NULL)")
        connection.execute(text("INSERT INTO sprint_vectors VALUES (:slot,CAST(:embedding AS vector))"), [
            {"slot": index, "embedding": json.dumps(vector, separators=(",",":"))}
            for index, vector in enumerate(vectors)
        ])
    return identities


def grow(engine, config, identities, previous, count, vector_count):
    if not config.postgres_db.startswith("sprint_load_") or config.postgres_port == 5432:
        raise RuntimeError("Load runner refuses a non-disposable database.")
    with engine.begin() as connection:
        started = perf_counter()
        if connection.scalar(text("SELECT current_database()")) != config.postgres_db:
            raise RuntimeError("Connected database is outside the load lab.")
        for _, project in identities:
            bindings = {
                "project": str(project), "start": previous+1, "last": count, "model": config.research_embedding_model,
                "dimensions": config.research_embedding_dimensions, "chunks": CHUNKS_PER_DOCUMENT, "vectors": vector_count,
            }
            connection.execute(text("""
                INSERT INTO research_documents
                  (id,project_id,filename,title,sha256,size_bytes,page_count,chunk_count,status,embedding_model,
                   embedding_dimensions,created_at,updated_at)
                SELECT md5(:project || ':doc:' || g)::uuid, CAST(:project AS uuid),
                       'load-fixture-' || g || '.pdf','Synthetic performance fixture ' || g,
                       repeat(md5(:project || ':digest:' || g),2),8192,:chunks,:chunks,'ready',:model,
                       :dimensions,now(),now()
                FROM generate_series(CAST(:start AS integer),CAST(:last AS integer)) AS g
            """), bindings)
            connection.execute(text("""
                INSERT INTO research_chunks
                  (id,project_id,document_id,position,page,content,embedding)
                SELECT md5(:project || ':chunk:' || g || ':' || p)::uuid, CAST(:project AS uuid),
                       md5(:project || ':doc:' || g)::uuid,p,p+1,
                       'Synthetic benchmark trace ' || g || ' page ' || p || '. ' ||
                       repeat('This fixture payload simulates stored research context. ',17),
                       sv.embedding
                FROM generate_series(CAST(:start AS integer),CAST(:last AS integer)) AS g
                CROSS JOIN generate_series(0,CAST(:chunks AS integer)-1) AS p
                JOIN sprint_vectors sv ON sv.slot=mod(g*11+p,:vectors)
            """), bindings)
        connection.exec_driver_sql("ANALYZE projects, research_documents, research_chunks")
        return (perf_counter()-started)*1000


def pool_tracking(engine):
    lock = Lock()
    values = {"active": 0, "peak": 0}

    @event.listens_for(engine, "checkout")
    def active(_connection, _record, _proxy):
        with lock:
            values["active"] += 1
            values["peak"] = max(values["peak"], values["active"])

    @event.listens_for(engine, "checkin")
    def returned(_connection, _record):
        with lock:
            values["active"] -= 1

    return values


def request(engine, config, identity, vector):
    from app.repositories import projects, research

    started = perf_counter()
    try:
        with Session(engine) as db:
            db.connection()
            acquired = perf_counter()
            projects.get_owned(db, identity[0], identity[1])
            query_start = perf_counter()
            results = research.retrieve(db, *identity, vector, config)
            query_ms = (perf_counter()-query_start)*1000
        return {"status": "ok", "count": len(results), "pool_ms": (acquired-started)*1000,
                "retrieval_ms": query_ms, "end_to_end_ms": (perf_counter()-started)*1000}
    except PoolTimeout:
        return {"status": "pool_timeout"}
    except Exception as exc:
        return {"status": "query_error", "class": type(exc).__name__}


def db_stats(engine):
    with engine.connect() as connection:
        result = connection.execute(text("""
            SELECT xact_commit, xact_rollback, blks_read, blks_hit, temp_bytes, deadlocks
            FROM pg_stat_database WHERE datname=current_database()
        """)).mappings().one()
    return dict(result)


def cpu_usec(snapshot):
    for line in (snapshot["cpu_stat"] or "").splitlines():
        item = line.split()
        if item[0] == "usage_usec":
            return int(item[1])
    return None


def pressure(engine, lab, config, identities, queries, users, tracking):
    hot = identities[0]
    def single(i):
        # Three quarters of traffic is to one hot project. Others spread load.
        identity = hot if i % 4 else identities[(i//4) % (TENANTS-1)+1]
        return request(engine, config, identity, queries[i % len(queries)])

    with ThreadPoolExecutor(max_workers=users) as pool:
        list(pool.map(single, range(users)))
        tracking["peak"] = 0
        before_db = db_stats(engine)
        before_cpu = cpu_usec(lab.resources())
        started = perf_counter()
        rows = list(pool.map(single, range(REQUESTS)))
        elapsed = perf_counter()-started
        measurements = lab.resources()
        after_cpu = cpu_usec(measurements)
        after_db = db_stats(engine)
        peak = tracking["peak"]
    successful = [row for row in rows if row["status"] == "ok"]
    return {
        "concurrency": users, "requests": len(rows), "successes": len(successful),
        "errors": sum(row["status"] == "query_error" for row in rows),
        "timeouts": sum(row["status"] == "pool_timeout" for row in rows),
        "throughput_successes_per_s": len(successful)/elapsed, "wall_s": elapsed,
        "peak_checked_out_connections": peak,
        "db_counter_delta": {key: after_db[key]-value for key,value in before_db.items()},
        "approx_db_cpu_cores": ((after_cpu-before_cpu)/1_000_000/elapsed
                               if after_cpu is not None and before_cpu is not None else None),
        "db_container_peak_bytes": int(measurements["memory_peak"]) if measurements["memory_peak"] else None,
        "timing_ms": {key: stats([row[key] for row in successful])
                      for key in ("pool_ms","retrieval_ms","end_to_end_ms")},
        "mean_results": (sum(row["count"] for row in successful)/len(successful) if successful else None),
        "samples": rows,
    }


def isolation(engine, config, identities, vector):
    from app.repositories import research

    with Session(engine) as db:
        owner, project = identities[0]
        other, neighbor = identities[1]
        return {
            "cross_owner_negative": not research.retrieve(db, other, project, vector, config),
            "independent_positive": bool(research.retrieve(db, other, neighbor, vector, config)),
            "owner_positive": bool(research.retrieve(db, owner, project, vector, config)),
        }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        data = json.loads(args.snapshot.read_bytes())
        vectors = list(data["passages"].values())
        queries = list(data["queries"].values())[:12]
        result = {
            "mode": "local_isolated_sql", "production_scale": "NOT VERIFIED", "dataset_sha256": data["dataset_sha256"],
            "workload": {"tenants": TENANTS, "chunks_per_document": CHUNKS_PER_DOCUMENT, "requests_per_cell": REQUESTS,
                         "concurrency": LEVELS, "db_cpu_limit": 4, "db_memory_limit_mib": 1536,
                         "hot_project_share": .75, "query_vectors_reused": len(queries),
                         "excluded_stages": ["provider_network","embedding","answer_generation","HTTP"]},
            "tiers": [],
        }
        with temporary_lab("load") as lab:
            config = lab.configure()
            engine = migrate_lab(config)
            try:
                identities = initialize(engine, vectors)
                tracking = pool_tracking(engine)
                previous = 0
                for count in TIERS:
                    seed_ms = grow(engine, config, identities, previous, count, len(vectors))
                    previous = count
                    engine.dispose()
                    first = request(engine, config, identities[0], queries[0])
                    result["tiers"].append({
                        "documents_per_project": count, "chunks_per_project": count*CHUNKS_PER_DOCUMENT,
                        "total_chunks": TENANTS*count*CHUNKS_PER_DOCUMENT, "seed_ms": seed_ms,
                        "pool_cold_first_query": first,
                        "cells": [pressure(engine, lab, config, identities, queries, users, tracking) for users in LEVELS],
                    })
                    print(f"Measured isolated {count*CHUNKS_PER_DOCUMENT:,}-chunk project at all concurrency levels.", flush=True)
                result["isolation"] = isolation(engine, config, identities, queries[0])
            finally:
                engine.dispose()
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, indent=2, allow_nan=False)+"\n", encoding="utf-8")
        return 0 if all(result["isolation"].values()) else 1
    except Exception as exc:
        import traceback
        cause = getattr(exc, "orig", None)
        frames = [(item.name,item.lineno) for item in traceback.extract_tb(exc.__traceback__) if "validation_load" in item.filename]
        print("Load validation stopped", type(exc).__name__, "SQLSTATE", getattr(cause, "sqlstate", None),
              type(cause).__name__, frames, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
