# Metadata Control Plane POC

This POC accepts ingestion contracts through FastAPI, registers metadata in Supabase PostgreSQL, creates GitHub pull requests, validates contracts, generates Iceberg DDL, and tracks lifecycle events.

## Contract lifecycle

`RECEIVED` → `PR_CREATED` → `VALIDATED` → `MERGED`

The generated DDL is currently uploaded as a GitHub Actions artifact. Databricks execution and a `TABLE_CREATED` confirmation are a later deployment phase; DDL generation alone does not create a Databricks table.

## Supabase setup

After merging the event-history change, open the Supabase SQL Editor and run:

`database/event-log-migration.sql`

This creates `metadata_control.contract_event_log` and its index. It does not modify or delete existing contract registry rows.

Keep the connection URL in the local `.env` file and the GitHub Actions repository secret `DATABASE_URL`. Never commit `.env` or paste the connection URL into source code.

## Run the API

Activate the project's virtual environment, install dependencies, and start FastAPI:

```bash
python3 -m pip install -r requirements.txt
python3 -m uvicorn api.main:app --reload
```

Swagger: http://127.0.0.1:8000/docs

## Unified event monitor

Open a second VS Code terminal in the repository root. Replay and follow events for one contract:

```bash
python3 -m services.monitor_contract_events --request-id REQ-EXAMPLE-001
```

Or follow all contract submissions:

```bash
python3 -m services.monitor_contract_events
```

The monitor first replays events already stored in PostgreSQL, then polls for new rows every two seconds. Press `Ctrl+C` to stop it. It requires the event-log migration to have been run in Supabase.

Events are recorded by:
- FastAPI: contract received, GitHub branch created, JSON uploaded, and PR created.
- GitHub Actions: CI started, contract validation result, DDL generation result, artifact upload result, and lifecycle status changes.
- GitHub merge workflow: PR merged and lifecycle status changed to `MERGED`.

Older submissions created before the event-log table existed do not have a detailed event history; their current status remains available in `metadata_control.contract_registry`.

## Verify a contract's event history

```sql
SELECT
    id,
    request_id,
    source,
    event_type,
    status,
    message,
    event_data,
    created_at
FROM metadata_control.contract_event_log
WHERE request_id = 'REQ-EXAMPLE-001'
ORDER BY id;
```

## Verify current contract status

```sql
SELECT
    request_id,
    contract_name,
    contract_version,
    pr_status,
    pr_number,
    pr_url,
    contract_date
FROM metadata_control.contract_registry
ORDER BY contract_date DESC;
```

## Event-log demonstration contract

The `customer_event_log_test` contract (`REQ-EVENT-LOG-20261226-001`) is a POC test submission used to verify that FastAPI and GitHub Actions write lifecycle events to `metadata_control.contract_event_log`.
