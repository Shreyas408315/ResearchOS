"""Minimal synthetic worker and runtime read boundary."""

from .contracts import Scope
from .isolation import Endpoint, IsolationError


def live_grants(endpoint: Endpoint, scope: Scope):
    if endpoint.role not in {"worker", "runtime"}:
        raise IsolationError("A scoped Stage B1 runtime endpoint is required")
    with endpoint.connect() as conn:
        return conn.execute("""
            SELECT * FROM stage_b1.live_grants WHERE owner_id=%s AND project_id=%s
            ORDER BY source_id,purpose
        """, scope.keys).fetchall()
