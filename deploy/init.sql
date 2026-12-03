-- Schema of record for P06. The API also runs an idempotent create_all at start-up, so this file and
-- the ORM model (app/store.py) must stay equivalent.
CREATE TABLE IF NOT EXISTS planning_runs (
    id              VARCHAR(36) PRIMARY KEY,
    tenant_id       VARCHAR(80) NOT NULL,
    idempotency_key VARCHAR(128) NOT NULL,
    fingerprint     VARCHAR(64) NOT NULL,
    status          VARCHAR(24) NOT NULL,
    created_at      TIMESTAMPTZ DEFAULT now(),
    record          JSONB NOT NULL,
    CONSTRAINT uq_run_idempotency UNIQUE (tenant_id, idempotency_key)
);
CREATE INDEX IF NOT EXISTS ix_planning_runs_tenant_id ON planning_runs (tenant_id);
