-- Applied by the Stage A lab only. Never read by application Alembic.
CREATE SCHEMA stage_a;
REVOKE ALL ON SCHEMA stage_a FROM PUBLIC;

CREATE TABLE stage_a.runs (
    run_id uuid PRIMARY KEY,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    create_key text NOT NULL CHECK (length(create_key) BETWEEN 1 AND 128),
    create_hash text NOT NULL CHECK (length(create_hash) = 64),
    fixture jsonb NOT NULL CHECK (jsonb_typeof(fixture) = 'object'),
    state text NOT NULL CHECK (state IN (
        'queued', 'planning', 'awaiting_scope_approval', 'running', 'critic_review',
        'revision_pending', 'awaiting_continuation', 'synthesizing', 'rendering',
        'cancel_requested', 'completed', 'abstained', 'failed', 'cancelled', 'expired'
    )),
    version bigint NOT NULL CHECK (version > 0),
    event_seq bigint NOT NULL DEFAULT 0 CHECK (event_seq >= 0),
    phase integer NOT NULL DEFAULT 1 CHECK (phase BETWEEN 1 AND 2),
    result_kind text CHECK (result_kind IN ('complete', 'partial', 'conflicting')),
    reason text,
    created_at timestamptz NOT NULL,
    expires_at timestamptz NOT NULL CHECK (expires_at > created_at),
    active_since timestamptz,
    elapsed_ms bigint NOT NULL DEFAULT 0 CHECK (elapsed_ms >= 0),
    active_limit_ms bigint NOT NULL CHECK (active_limit_ms > 0),
    hold_until timestamptz,
    challenge text CHECK (length(challenge) = 64),
    resume_to text CHECK (resume_to IN ('planning', 'running', 'critic_review', 'synthesizing')),
    skip_ids uuid[] NOT NULL DEFAULT '{}',
    lease_owner uuid,
    lease_until timestamptz,
    fence bigint NOT NULL DEFAULT 0 CHECK (fence >= 0),
    recoveries integer NOT NULL DEFAULT 0 CHECK (recoveries BETWEEN 0 AND 3),
    cancel_requested_at timestamptz,
    token_budget integer NOT NULL CHECK (token_budget >= 0),
    UNIQUE (owner_id, project_id, run_id),
    UNIQUE (owner_id, project_id, create_key),
    CHECK ((state = 'completed') = (result_kind IS NOT NULL)),
    CHECK ((lease_owner IS NULL) = (lease_until IS NULL)),
    CHECK ((state IN ('awaiting_scope_approval','awaiting_continuation')) = (hold_until IS NOT NULL)),
    CHECK ((hold_until IS NULL) = (challenge IS NULL) AND (hold_until IS NULL) = (resume_to IS NULL)),
    CHECK ((state IN ('queued','planning','running','critic_review','revision_pending','synthesizing','rendering'))
           = (active_since IS NOT NULL)),
    CHECK ((state IN ('cancel_requested','cancelled')) = (cancel_requested_at IS NOT NULL))
);
CREATE INDEX stage_a_queue ON stage_a.runs (owner_id, project_id, created_at, run_id)
WHERE state IN ('queued','planning','running','critic_review','revision_pending','synthesizing','rendering');

CREATE TABLE stage_a.steps (
    step_id uuid PRIMARY KEY,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    run_id uuid NOT NULL,
    phase integer NOT NULL CHECK (phase BETWEEN 1 AND 2),
    role text NOT NULL CHECK (role IN ('planner','analyst','critic','synthesis','renderer')),
    subtask integer NOT NULL CHECK (subtask BETWEEN 0 AND 5),
    input_digest text NOT NULL CHECK (length(input_digest) = 64),
    state text NOT NULL CHECK (state IN ('blocked','ready','running','succeeded','skipped','failed','ambiguous')),
    attempt_no integer NOT NULL DEFAULT 0 CHECK (attempt_no BETWEEN 0 AND 2),
    checkpoint jsonb,
    UNIQUE (owner_id, project_id, run_id, step_id),
    UNIQUE (owner_id, project_id, run_id, phase, role, subtask, input_digest),
    FOREIGN KEY (owner_id, project_id, run_id) REFERENCES stage_a.runs(owner_id, project_id, run_id) ON DELETE CASCADE,
    CHECK ((state = 'succeeded') = (checkpoint IS NOT NULL))
);

CREATE TABLE stage_a.attempts (
    attempt_id uuid PRIMARY KEY,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    run_id uuid NOT NULL,
    step_id uuid NOT NULL,
    ordinal integer NOT NULL CHECK (ordinal BETWEEN 1 AND 2),
    fence bigint NOT NULL CHECK (fence > 0),
    gateway_id uuid UNIQUE,
    status text NOT NULL CHECK (status IN (
        'reserved','dispatched','succeeded','local_failure','provider_failed','abandoned','ambiguous'
    )),
    reserved_at timestamptz NOT NULL,
    intent_at timestamptz,
    finished_at timestamptz,
    UNIQUE (owner_id, project_id, run_id, attempt_id),
    UNIQUE (owner_id, project_id, run_id, step_id, ordinal),
    FOREIGN KEY (owner_id, project_id, run_id, step_id)
        REFERENCES stage_a.steps(owner_id, project_id, run_id, step_id) ON DELETE CASCADE,
    CHECK (status NOT IN ('dispatched','provider_failed','ambiguous') OR (intent_at IS NOT NULL AND gateway_id IS NOT NULL)),
    CHECK ((status IN ('reserved','dispatched')) = (finished_at IS NULL)),
    CHECK (status NOT IN ('abandoned','local_failure','reserved') OR intent_at IS NULL)
);
CREATE UNIQUE INDEX stage_a_live_attempt ON stage_a.attempts (step_id) WHERE status IN ('reserved','dispatched');

CREATE TABLE stage_a.events (
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    run_id uuid NOT NULL,
    seq bigint NOT NULL CHECK (seq > 0),
    version bigint NOT NULL CHECK (version > 0),
    actor text NOT NULL CHECK (actor IN ('owner','worker','timer')),
    event text NOT NULL,
    event_key text NOT NULL,
    command_hash text,
    state text NOT NULL CHECK (state IN (
        'queued','planning','awaiting_scope_approval','running','critic_review',
        'revision_pending','awaiting_continuation','synthesizing','rendering',
        'cancel_requested','completed','abstained','failed','cancelled','expired'
    )),
    recorded_at timestamptz NOT NULL,
    detail jsonb NOT NULL DEFAULT '{}',
    PRIMARY KEY (owner_id, project_id, run_id, seq),
    UNIQUE (owner_id, project_id, run_id, event_key),
    FOREIGN KEY (owner_id, project_id, run_id) REFERENCES stage_a.runs(owner_id, project_id, run_id) ON DELETE CASCADE
);

CREATE TABLE stage_a.reservations (
    reservation_id uuid PRIMARY KEY,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    run_id uuid NOT NULL,
    attempt_id uuid NOT NULL,
    status text NOT NULL CHECK (status IN ('held','settled','released','in_doubt')),
    held_tokens integer NOT NULL CHECK (held_tokens > 0),
    observed_tokens integer CHECK (observed_tokens BETWEEN 0 AND held_tokens),
    estimated_cost numeric(26,12) CHECK (estimated_cost IS NULL),
    UNIQUE (owner_id, project_id, run_id, attempt_id),
    FOREIGN KEY (owner_id, project_id, run_id, attempt_id)
        REFERENCES stage_a.attempts(owner_id, project_id, run_id, attempt_id) ON DELETE CASCADE,
    CHECK (status = 'settled' OR observed_tokens IS NULL)
);

CREATE FUNCTION stage_a.guard_run() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.state IN ('completed','abstained','failed','cancelled','expired') AND NEW.state <> OLD.state THEN
        RAISE EXCEPTION 'Terminal Stage A run' USING ERRCODE='42501';
    END IF;
    IF NEW.fence < OLD.fence OR NEW.version < OLD.version OR NEW.event_seq < OLD.event_seq THEN
        RAISE EXCEPTION 'Stage A counters cannot go backwards' USING ERRCODE='42501';
    END IF;
    IF pg_has_role(current_user, 'stagea_workers', 'member') AND current_user LIKE 'stagea_worker_%'
       AND NEW.state <> OLD.state AND (
           NEW.state = 'cancel_requested'
           OR (OLD.state IN ('awaiting_scope_approval','awaiting_continuation') AND NEW.state <> 'expired')
       ) THEN
        RAISE EXCEPTION 'An owner command is required' USING ERRCODE='42501';
    END IF;
    IF OLD.state = 'cancel_requested' AND NEW.state NOT IN ('cancel_requested','cancelled') THEN
        RAISE EXCEPTION 'Cancellation must finalize' USING ERRCODE='42501';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER guard_run BEFORE UPDATE ON stage_a.runs FOR EACH ROW EXECUTE FUNCTION stage_a.guard_run();

CREATE FUNCTION stage_a.guard_event() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF current_user LIKE 'stagea_worker_%' AND (
        NEW.actor = 'owner' OR NEW.command_hash IS NOT NULL OR NEW.event IN (
            'RUN_CREATED','CANCEL_REQUESTED','SCOPE_APPROVED','SCOPE_REJECTED','CONTINUATION_ACCEPTED'
        )
    ) THEN
        RAISE EXCEPTION 'A worker cannot record an owner command' USING ERRCODE='42501';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER guard_event BEFORE INSERT ON stage_a.events FOR EACH ROW EXECUTE FUNCTION stage_a.guard_event();
