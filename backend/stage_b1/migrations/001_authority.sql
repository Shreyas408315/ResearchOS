-- Applied only by the disposable Stage B1 runner.
CREATE SCHEMA stage_b1;
REVOKE ALL ON SCHEMA stage_b1 FROM PUBLIC;

CREATE TABLE stage_b1.cohorts (
    cohort_id uuid PRIMARY KEY,
    custodian_key text NOT NULL CHECK (custodian_key ~ '^[0-9a-f]{64}$'),
    generation bigint NOT NULL DEFAULT 0 CHECK (generation >= 0)
);
CREATE TABLE stage_b1.pins (
    cohort_id uuid NOT NULL REFERENCES stage_b1.cohorts,
    generation bigint NOT NULL CHECK (generation > 0),
    body jsonb NOT NULL CHECK (jsonb_typeof(body) = 'object'),
    PRIMARY KEY (cohort_id, generation),
    CHECK ((body ->> 'cohort_id') IS NOT DISTINCT FROM cohort_id::text),
    CHECK ((body ->> 'generation') IS NOT DISTINCT FROM generation::text)
);
CREATE FUNCTION stage_b1.guard_generation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.generation <> OLD.generation + 1 OR NOT EXISTS (
        SELECT 1 FROM stage_b1.pins WHERE cohort_id=NEW.cohort_id AND generation=NEW.generation
    ) THEN
        RAISE EXCEPTION 'Invalid B1 pin generation' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER guard_generation BEFORE UPDATE ON stage_b1.cohorts
FOR EACH ROW WHEN (NEW.generation IS DISTINCT FROM OLD.generation)
EXECUTE FUNCTION stage_b1.guard_generation();
CREATE TABLE stage_b1.projects (
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL UNIQUE,
    cohort_id uuid NOT NULL REFERENCES stage_b1.cohorts,
    owner_actor text NOT NULL,
    PRIMARY KEY (owner_id, project_id),
    UNIQUE (owner_id, project_id, cohort_id)
);
CREATE TABLE stage_b1.role_scopes (
    db_role name PRIMARY KEY,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    FOREIGN KEY (owner_id, project_id) REFERENCES stage_b1.projects
);
CREATE TABLE stage_b1.documents (
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    document_id uuid NOT NULL,
    body jsonb NOT NULL CHECK (jsonb_typeof(body) = 'object'),
    PRIMARY KEY (owner_id, project_id, document_id),
    FOREIGN KEY (owner_id, project_id) REFERENCES stage_b1.projects
);
CREATE TABLE stage_b1.events (
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    cohort_id uuid NOT NULL,
    epoch bigint NOT NULL CHECK (epoch > 0),
    digest text NOT NULL CHECK (digest ~ '^[0-9a-f]{64}$'),
    kind text NOT NULL CHECK (kind IN ('projection', 'denial')),
    pin_generation bigint,
    body jsonb NOT NULL CHECK (jsonb_typeof(body) = 'object'),
    signature text NOT NULL CHECK (signature ~ '^[0-9a-f]{128}$'),
    recorded_at timestamptz NOT NULL,
    PRIMARY KEY (owner_id, project_id, epoch),
    UNIQUE (owner_id, project_id, digest),
    FOREIGN KEY (owner_id, project_id, cohort_id) REFERENCES stage_b1.projects(owner_id, project_id, cohort_id),
    FOREIGN KEY (cohort_id, pin_generation) REFERENCES stage_b1.pins,
    CHECK ((kind = 'projection') = (pin_generation IS NOT NULL))
);
CREATE UNIQUE INDEX b1_denial_notice ON stage_b1.events
    (owner_id, project_id, (body ->> 'notice_digest')) WHERE kind = 'denial';
CREATE TABLE stage_b1.grants (
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    epoch bigint NOT NULL,
    grant_id uuid NOT NULL,
    document_id uuid NOT NULL,
    source_id text NOT NULL,
    file_sha256 text NOT NULL CHECK (file_sha256 ~ '^[0-9a-f]{64}$'),
    body jsonb NOT NULL CHECK (jsonb_typeof(body) = 'object'),
    PRIMARY KEY (owner_id, project_id, epoch, grant_id),
    UNIQUE (owner_id, project_id, epoch, source_id),
    UNIQUE (owner_id, project_id, epoch, document_id),
    FOREIGN KEY (owner_id, project_id, epoch) REFERENCES stage_b1.events,
    FOREIGN KEY (owner_id, project_id, document_id) REFERENCES stage_b1.documents
);

-- Importer can serialize authority changes without UPDATE access to grants or history.
CREATE FUNCTION stage_b1.lock_scope(wanted_owner uuid, wanted_project uuid, wanted_cohort uuid)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, stage_b1 AS $$
BEGIN
    PERFORM 1 FROM stage_b1.cohorts WHERE cohort_id = wanted_cohort FOR SHARE;
    IF NOT FOUND THEN
        RETURN false;
    END IF;
    PERFORM 1 FROM stage_b1.projects
       WHERE owner_id = wanted_owner AND project_id = wanted_project AND cohort_id = wanted_cohort FOR UPDATE;
    IF NOT FOUND THEN
        RETURN false;
    END IF;
    PERFORM 1 FROM stage_b1.events
        WHERE owner_id = wanted_owner AND project_id = wanted_project ORDER BY epoch DESC LIMIT 1 FOR UPDATE;
    RETURN true;
END
$$;
REVOKE ALL ON FUNCTION stage_b1.lock_scope(uuid, uuid, uuid) FROM PUBLIC;

CREATE VIEW stage_b1.live_grants WITH (security_barrier=true) AS
WITH observed AS MATERIALIZED (SELECT clock_timestamp() AS now)
SELECT g.owner_id, g.project_id, g.epoch, g.grant_id, g.document_id, g.source_id, g.file_sha256,
       g.body ->> 'revision' AS revision, g.body ->> 'approval_digest' AS approval_digest,
       g.body ->> 'rights_digest' AS rights_digest, e.body -> 'journal' AS journal, purpose.value AS purpose
FROM stage_b1.role_scopes s
JOIN stage_b1.projects pr USING (owner_id, project_id)
JOIN stage_b1.cohorts c ON c.cohort_id = pr.cohort_id
JOIN LATERAL (
    SELECT ep.* FROM stage_b1.events ep
    WHERE ep.owner_id=s.owner_id AND ep.project_id=s.project_id AND ep.kind='projection'
    ORDER BY ep.epoch DESC LIMIT 1
) e ON e.pin_generation = c.generation
JOIN stage_b1.pins pin ON pin.cohort_id=c.cohort_id AND pin.generation=c.generation
JOIN stage_b1.grants g ON (g.owner_id, g.project_id, g.epoch) = (e.owner_id, e.project_id, e.epoch)
CROSS JOIN observed
CROSS JOIN LATERAL jsonb_array_elements_text(g.body -> 'purposes') AS purpose(value)
WHERE s.db_role = session_user
  AND current_setting('transaction_isolation') = 'read committed'
  AND observed.now >= (pin.body ->> 'effective_at')::timestamptz
  AND observed.now < (pin.body ->> 'expires_at')::timestamptz
  AND observed.now >= (e.body ->> 'effective_at')::timestamptz
  AND observed.now < (e.body ->> 'expires_at')::timestamptz
  AND NOT EXISTS (
      SELECT 1 FROM stage_b1.events denial
      WHERE (denial.owner_id, denial.project_id) = (g.owner_id, g.project_id) AND denial.kind='denial'
        AND ((denial.body ->> 'suspend_all')::boolean OR EXISTS (
            SELECT 1 FROM jsonb_array_elements(denial.body -> 'targets') AS target(value)
            WHERE (target.value ->> 'source_id'=g.source_id OR target.value ->> 'file_sha256'=g.file_sha256)
              AND ((target.value -> 'purposes') ? purpose.value OR (target.value -> 'purposes') ? 'library_evidence')
        ))
  );
