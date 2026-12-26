-- Run this migration in the Supabase SQL Editor after PR #9 is merged.
-- It creates only the append-only execution history table and its index.
-- Existing contract_registry rows are not modified or deleted.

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
