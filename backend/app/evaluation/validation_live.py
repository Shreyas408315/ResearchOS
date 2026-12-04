"""Run source-scoped live cases through the authenticated production endpoint."""

import argparse
import json
import logging
import re
import secrets
import sys
from dataclasses import asdict
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

from fastapi import Request
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.evaluation.validation_lab import BACKEND, migrate_lab, temporary_lab
from app.evaluation.validation_sprint_cases import live_cases

STOP_CODES = {
    "provider_rate_limited", "provider_unavailable", "daily_quota_exceeded", "deadline_exceeded",
}
SECRET_PATTERN = re.compile(r"\b(?:AIza[A-Za-z0-9_-]{25,}|eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+)\b")


def safe_value(data, markers):
    if isinstance(data, str):
        for marker in markers:
            if marker:
                data = data.replace(marker, "[redacted]")
        return SECRET_PATTERN.sub("[redacted]", data)
    if isinstance(data, dict):
        return {key: safe_value(value, markers) for key, value in data.items()}
    if isinstance(data, (list, tuple)):
        return [safe_value(value, markers) for value in data]
    return data


def checkpoint(path, values, markers):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(safe_value(values, markers), indent=2, allow_nan=False)+"\n", encoding="utf-8")
    temporary.replace(path)


def check_answer(case, response, trace):
    if response.status_code != 200:
        code = response.json().get("error", {}).get("code", "validation_http_error")
        return {"result": "NOT VERIFIED", "reason": code, "http_status": response.status_code}
    body = response.json()
    result = {"result": "completed", "reason": None, "http_status": 200, "answer": body, "claims": trace.get("claims", [])}
    if case.group == "unanswerable":
        if body["status"] == "insufficient_evidence" and not body["citations"] and not result["claims"]:
            result["result"] = "PASS" if "generation_ms" in trace else "retrieval_only_abstention"
            result["reason"] = body.get("reason")
        else:
            result["result"] = "REVIEW"
            result["reason"] = "answered_a_no_evidence_question"
    return result


def prepare_users(engine, benchmark, snapshot, config):
    from app.core.security import passwords
    from app.evaluation.retrieval import seed
    from app.models import User

    password = secrets.token_urlsafe(24)
    password_hash = passwords.hash(password)
    with Session(engine) as db:
        scopes = seed(db, benchmark, snapshot, config)
        credentials = {}
        for key, scope in scopes.items():
            user = db.get(User, scope.owner)
            user.email = f"validation-{key}@example.org"
            user.hashed_password = password_hash
            credentials[key] = {"email": user.email, "password": password}
        db.commit()
    return scopes, credentials


def scope_checks(client, scopes, headers):
    left, right = scopes["alder"], scopes["mica"]
    base = f"/api/v1/projects/{left.project}"
    # All rejected paths stop before a provider call.
    missing = client.post(base+"/research/ask", json={"question": "What was sampled?"})
    outsider = client.post(base+"/research/ask", headers=headers["mica"], json={"question": "What was sampled?"})
    library = client.get(base+"/documents", headers=headers["mica"])
    sibling = f"/api/v1/projects/{left.canary_project}"
    sibling_docs = client.get(sibling+"/documents", headers=headers["alder"]).json()
    item, = sibling_docs
    link = f"/documents/{item['id']}/sources/{left.canary_chunk}"
    proper = client.get(sibling+link, headers=headers["alder"])
    wrong_project = client.get(base+link, headers=headers["alder"])
    wrong_owner = client.get(sibling+link, headers=headers["mica"])
    other = client.get(f"/api/v1/projects/{right.project}/documents", headers=headers["mica"])
    return {
        "anonymous_denied": missing.status_code == 401,
        "different_owner_ask_denied": outsider.status_code == 404,
        "different_owner_library_denied": library.status_code == 404,
        "positive_sibling_citation": proper.status_code == 200 and proper.json()["page"] == 1,
        "sibling_citation_denied": wrong_project.status_code == 404,
        "different_owner_citation_denied": wrong_owner.status_code == 404,
        "second_owner_can_open_own_project": other.status_code == 200 and len(other.json()) == 3,
    }


def collect(engine, config, benchmark, snapshot, path, result, markers):
    from app.api.v1.endpoints import research as endpoint
    from app.db.session import get_db
    from app.evaluation.retrieval import stable_id
    from app.main import app
    from app.models import AIUsage
    from app.repositories import research
    from app.services.research_grounding import GroundedDecision

    scopes, credentials = prepare_users(engine, benchmark, snapshot, config)
    markers.append(next(iter(credentials.values()))["password"])
    known = {stable_id(benchmark, "passage", key): key for key in benchmark.catalog}
    sections = {item.id: item for item in benchmark.questions}
    trace = {}
    original_retrieve, original_validate = research.retrieve, endpoint.validate_answer
    original_embedder = endpoint.get_embedder

    class ObservedEmbedder:
        def __init__(self, delegate):
            self.delegate = delegate

        async def embed_many(self, contents):
            start = perf_counter()
            try:
                return await self.delegate.embed_many(contents)
            finally:
                trace["embedding_ms"] = (perf_counter()-start)*1000

    def embedder(request: Request):
        provider = original_embedder(request)
        return ObservedEmbedder(provider) if provider else None

    def measured_retrieve(db, owner, project, vector, settings):
        start = perf_counter()
        hits = original_retrieve(db, owner, project, vector, settings)
        trace["retrieval_ms"] = (perf_counter()-start)*1000
        if (owner, project) != trace["expected_scope"]:
            raise RuntimeError("Retrieval ran against an unexpected synthetic project.")
        captured = []
        for hit in hits:
            key = known.get(hit.id)
            entry = benchmark.catalog.get(key)
            if (entry is None or entry.scope != trace["scope"] or entry.text != hit.content or entry.page != hit.page
                    or stable_id(benchmark, "document", entry.document) != hit.document_id):
                raise RuntimeError("Provider input would include an unauthorized passage.")
            captured.append({"passage": key, "document": entry.document, "page": hit.page,
                             "reference": len(captured)+1, "distance": hit.distance})
        trace["retrieved"] = captured
        return hits

    def measured_validate(output, passages):
        validated = original_validate(output, passages)
        stripped = output.strip()
        if stripped.startswith("\x60\x60\x60") and stripped.endswith("\x60\x60\x60"):
            stripped = re.sub(r"^\x60\x60\x60(?:json)?\s*", "", stripped[:-3], count=1, flags=re.IGNORECASE)
        decision = GroundedDecision.model_validate_json(stripped)
        trace["claims"] = [item.model_dump(mode="json") for item in decision.claims]
        return validated

    def lab_session():
        with Session(engine, expire_on_commit=False) as session:
            yield session

    with patch.dict(app.dependency_overrides, {get_db: lab_session}), TestClient(
        app, base_url="https://testserver", headers={"X-ResearchOS-Request": "1"},
    ) as client:
        gateway = app.state.ai_gateway
        generate = gateway.generate

        async def timed_generate(audit, text, project_metadata=None):
            trace["request_id"] = audit.request_id
            start = perf_counter()
            try:
                return await generate(audit, text, project_metadata)
            finally:
                trace["generation_ms"] = (perf_counter()-start)*1000

        headers = {}
        for scope, credential in credentials.items():
            login = client.post("/api/v1/auth/login", json=credential)
            if login.status_code != 200:
                raise RuntimeError("Synthetic account authentication failed.")
            token = login.json()["access_token"]
            markers.append(token)
            headers[scope] = {"Authorization": f"Bearer {token}"}
        result["isolation"] = scope_checks(client, scopes, headers)
        if not all(result["isolation"].values()):
            raise RuntimeError("Project and source authorization failed.")
        with patch.dict(app.dependency_overrides, {endpoint.get_embedder: embedder}), \
                patch.object(research, "retrieve", measured_retrieve), \
                patch.object(endpoint, "validate_answer", measured_validate), \
                patch.object(gateway, "generate", timed_generate):
            for case in live_cases(benchmark):
                row = result["cases"][case.id]
                if "http_status" in row:
                    continue
                if result["stop_reason"]:
                    row["reason"] = "after_stop_" + result["stop_reason"]
                    continue
                scope = scopes[case.scope]
                trace.clear()
                trace.update(expected_scope=(scope.owner, scope.project), scope=case.scope)
                row["result"] = "IN FLIGHT"
                checkpoint(path, result, markers)
                start = perf_counter()
                response = client.post(f"/api/v1/projects/{scope.project}/research/ask", headers=headers[case.scope],
                                       json={"question": case.question})
                row["end_to_end_ms"] = (perf_counter()-start)*1000
                row.update(check_answer(case, response, trace))
                row["retrieved"] = trace.get("retrieved", [])
                for key in ("embedding_ms", "retrieval_ms", "generation_ms"):
                    row[key] = trace.get(key)
                if "request_id" in trace:
                    with Session(engine) as db:
                        event = db.get(AIUsage, trace["request_id"])
                        if not event or event.user_id != scope.owner:
                            raise RuntimeError("Gateway ledger user or request association failed.")
                        row["usage"] = {
                            "outcome": event.outcome, "primary_model": event.primary_model, "model": event.provider_model,
                            "attempts": event.attempt_count, "retries": event.retry_count, "fallback": event.fallback_model,
                            "input_tokens": event.input_tokens, "output_tokens": event.output_tokens,
                            "total_tokens": event.total_tokens, "reasoning_tokens": event.reasoning_tokens,
                            "ledger_user_verified": True,
                        }
                reason = row.get("reason")
                if reason in STOP_CODES:
                    result["stop_reason"] = reason
                if reason == "ambiguous_timeout" and sum(
                    item.get("reason") == "ambiguous_timeout" for item in result["cases"].values()
                ) >= 2:
                    result["stop_reason"] = "ambiguous_timeout"
                if row["http_status"] != 200 and row["embedding_ms"] is not None and row["retrieval_ms"] is None:
                    result["stop_reason"] = reason or "embedding_failure"
                if case.source_question:
                    row["expected_facts"] = [item.model_dump(mode="json") for item in sections[case.source_question].facts]
                checkpoint(path, result, markers)
                print(case.id, row["result"], row.get("reason") or row.get("answer", {}).get("status", ""), flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--live", action="store_true", required=True, help="Authorize this bounded synthetic live pilot.")
    parser.add_argument("--resume-after-single-timeout", action="store_true",
                        help="Resume unsubmitted cases once after one timeout. Never resubmit an attempted case.")
    args = parser.parse_args(argv)
    if args.output.exists() and not args.resume_after_single_timeout:
        print("Existing live capture retained.", file=sys.stderr)
        return 1
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpx2").setLevel(logging.WARNING)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    try:
        from app.core.config import settings
        from app.evaluation.dataset import load_dataset
        from app.evaluation.retrieval import VectorSnapshot
        from app.services.ai.catalog import Task
        from app.services.ai.routing import ModelRouter

        original = settings()
        benchmark = load_dataset(BACKEND/"evaluation"/"datasets"/"retrieval-v1.json")
        snapshot = VectorSnapshot.model_validate_json(args.snapshot.read_bytes())
        snapshot.validate_for(benchmark, original)
        markers = [original.postgres_password.get_secret_value(), original.jwt_secret.get_secret_value()]
        if original.gemini_api_key:
            markers.append(original.gemini_api_key.get_secret_value())
        tier, models = ModelRouter(original).route(Task.ANALYZE)
        result = {
            "dataset_sha256": benchmark.sha256, "mode": "authenticated_live", "stop_reason": None,
            "source_catalog": {key: asdict(value) for key, value in benchmark.catalog.items()},
            "gateway": {"task": Task.ANALYZE, "tier": tier, "model_ids": [item.model_id for item in models],
                        "gateway_timeout_seconds": original.ai_total_timeout_seconds,
                        "attempt_timeout_seconds": original.ai_provider_timeout_seconds, "retries": original.ai_max_retries,
                        "fallbacks": original.ai_max_fallbacks},
            "cases": {case.id: {**asdict(case), "result": "NOT VERIFIED", "reason": "not_attempted"}
                      for case in live_cases(benchmark)},
        }
        if args.resume_after_single_timeout:
            saved = json.loads(args.output.read_bytes())
            if (
                saved.get("stop_reason") != "ambiguous_timeout" or saved.get("resumed_after_timeout")
                or saved["dataset_sha256"] != result["dataset_sha256"] or saved["gateway"] != result["gateway"]
                or saved["cases"].keys() != result["cases"].keys()
                or sum(row.get("reason") == "ambiguous_timeout" for row in saved["cases"].values()) != 1
                or any(row["result"] == "IN FLIGHT" for row in saved["cases"].values())
            ):
                raise ValueError("Live capture is ineligible for a safe resume.")
            result = saved
            result["stop_reason"] = None
            result["resumed_after_timeout"] = True
        if not original.gemini_api_key or not original.ai_gateway_enabled or not models:
            result["stop_reason"] = "provider_unavailable_at_preflight"
        else:
            with temporary_lab("live") as lab:
                config = lab.configure()
                markers.extend([config.postgres_password.get_secret_value(), config.jwt_secret.get_secret_value()])
                engine = migrate_lab(config)
                try:
                    collect(engine, config, benchmark, snapshot, args.output, result, markers)
                finally:
                    engine.dispose()
        checkpoint(args.output, result, markers)
        print("Live capture complete.", flush=True)
        return 0
    except Exception as exc:
        import traceback
        frames = [(frame.name, frame.lineno) for frame in traceback.extract_tb(exc.__traceback__)[-3:]]
        print(f"Validation live runner stopped ({type(exc).__name__}, {frames}). Details withheld.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
