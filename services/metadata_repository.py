import os
from pathlib import Path
from typing import Any

import psycopg
from dotenv import load_dotenv
from psycopg.types.json import Jsonb


PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

DATABASE_URL = os.getenv("DATABASE_URL")


def get_connection():
    """Open a TLS-protected connection to the PostgreSQL metadata registry."""
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL is missing from the project .env file.")

    return psycopg.connect(
        DATABASE_URL,
        sslmode="require",
        connect_timeout=10,
    )


def log_contract_event(
    request_id: str,
    source: str,
    event_type: str,
    message: str,
    status: str | None = None,
    event_data: dict[str, Any] | None = None,
) -> None:
    """Append an immutable execution event for a registered contract."""
    query = """
        INSERT INTO metadata_control.contract_event_log (
            request_id,
            source,
            event_type,
            status,
            message,
            event_data
        )
        VALUES (%s, %s, %s, %s, %s, %s)
    """

    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                query,
                (
                    request_id,
                    source,
                    event_type,
                    status,
                    message,
                    Jsonb(event_data or {}),
                ),
            )


def fetch_contract_events(
    after_id: int = 0,
    request_id: str | None = None,
    limit: int = 200,
) -> list[dict[str, Any]]:
    """Fetch event rows in ascending ID order for replay and live monitoring."""
    if request_id:
        query = """
            SELECT id, request_id, source, event_type, status,
                   message, event_data, created_at
            FROM metadata_control.contract_event_log
            WHERE id > %s AND request_id = %s
            ORDER BY id
            LIMIT %s
        """
        params = (after_id, request_id, limit)
    else:
        query = """
            SELECT id, request_id, source, event_type, status,
                   message, event_data, created_at
            FROM metadata_control.contract_event_log
            WHERE id > %s
            ORDER BY id
            LIMIT %s
        """
        params = (after_id, limit)

    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(query, params)
            rows = cursor.fetchall()

    return [
        {
            "id": row[0],
            "request_id": row[1],
            "source": row[2],
            "event_type": row[3],
            "status": row[4],
            "message": row[5],
            "event_data": row[6],
            "created_at": row[7],
        }
        for row in rows
    ]


def create_contract_record(
    request_id: str,
    contract_id: str,
    contract_name: str,
    contract_version: str,
    contact_id: str | None,
    contract_json: dict[str, Any],
) -> None:
    """Register the original JSON and its first event atomically."""
    insert_query = """
        INSERT INTO metadata_control.contract_registry (
            request_id,
            contract_id,
            contract_name,
            contract_version,
            contact_id,
            contract_json,
            pr_status
        )
        VALUES (%s, %s, %s, %s, %s, %s, 'RECEIVED')
    """
    event_query = """
        INSERT INTO metadata_control.contract_event_log (
            request_id, source, event_type, status, message, event_data
        )
        VALUES (%s, 'FASTAPI', 'CONTRACT_RECEIVED', 'RECEIVED', %s, %s)
    """

    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                insert_query,
                (
                    request_id,
                    contract_id,
                    contract_name,
                    contract_version,
                    contact_id,
                    Jsonb(contract_json),
                ),
            )
            cursor.execute(
                event_query,
                (
                    request_id,
                    "Contract received and registered in PostgreSQL.",
                    Jsonb({"contract_id": contract_id, "version": contract_version}),
                ),
            )


def update_contract_pr(
    request_id: str,
    pr_number: int,
    pr_url: str,
) -> None:
    """Save GitHub PR details and record the PR_CREATED lifecycle event."""
    update_query = """
        UPDATE metadata_control.contract_registry
        SET
            pr_number = %s,
            pr_url = %s,
            pr_status = 'PR_CREATED'
        WHERE request_id = %s
    """
    event_query = """
        INSERT INTO metadata_control.contract_event_log (
            request_id, source, event_type, status, message, event_data
        )
        VALUES (%s, 'FASTAPI', 'GITHUB_PR_CREATED', 'PR_CREATED', %s, %s)
    """

    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(update_query, (pr_number, pr_url, request_id))
            if cursor.rowcount == 0:
                raise ValueError(f"No contract registry record found for {request_id}.")
            cursor.execute(
                event_query,
                (
                    request_id,
                    f"GitHub Pull Request #{pr_number} created.",
                    Jsonb({"pr_number": pr_number, "pr_url": pr_url}),
                ),
            )


def update_contract_status(
    request_id: str,
    status: str,
    source: str = "SYSTEM",
    event_type: str = "STATUS_CHANGED",
    message: str | None = None,
) -> None:
    """Update lifecycle status and append a corresponding history event."""
    allowed_statuses = {
        "RECEIVED",
        "PR_CREATED",
        "VALIDATED",
        "FAILED",
        "MERGED",
    }
    if status not in allowed_statuses:
        raise ValueError(f"Unsupported contract status: {status}")

    update_query = """
        UPDATE metadata_control.contract_registry
        SET pr_status = %s
        WHERE request_id = %s
    """
    event_query = """
        INSERT INTO metadata_control.contract_event_log (
            request_id, source, event_type, status, message, event_data
        )
        VALUES (%s, %s, %s, %s, %s, %s)
    """

    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(update_query, (status, request_id))
            if cursor.rowcount == 0:
                raise ValueError(f"No contract registry record found for {request_id}.")
            cursor.execute(
                event_query,
                (
                    request_id,
                    source,
                    event_type,
                    status,
                    message or f"Contract lifecycle status updated to {status}.",
                    Jsonb({"status": status}),
                ),
            )
