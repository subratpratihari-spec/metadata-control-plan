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
