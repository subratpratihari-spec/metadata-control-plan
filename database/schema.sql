CREATE SCHEMA IF NOT EXISTS metadata_control;

CREATE TABLE IF NOT EXISTS metadata_control.contract_registry (
    request_id       VARCHAR(100) PRIMARY KEY,
    contract_id      VARCHAR(250) NOT NULL,
    contract_name    VARCHAR(150) NOT NULL,
    contract_version VARCHAR(50),
    contact_id       VARCHAR(255),
    contract_date    TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    pr_status        VARCHAR(30) NOT NULL DEFAULT 'RECEIVED',
    contract_json    JSONB NOT NULL,
    pr_number        BIGINT,
    pr_url           TEXT,
    CONSTRAINT chk_contract_registry_pr_status
        CHECK (pr_status IN (
            'RECEIVED',
            'PR_CREATED',
            'VALIDATED',
            'FAILED',
            'MERGED'
        ))
);

-- Append-only execution history used by the unified terminal monitor.
CREATE TABLE IF NOT EXISTS metadata_control.contract_event_log (
    id           BIGSERIAL PRIMARY KEY,
    request_id   VARCHAR(100) NOT NULL
                 REFERENCES metadata_control.contract_registry(request_id)
                 ON DELETE CASCADE,
    source       VARCHAR(40) NOT NULL,
    event_type   VARCHAR(80) NOT NULL,
    status       VARCHAR(30),
    message      TEXT NOT NULL,
    event_data   JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_contract_event_log_request_id_id
    ON metadata_control.contract_event_log (request_id, id);
