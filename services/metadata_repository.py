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


def create_contract_record(
    request_id: str,
    contract_id: str,
    contract_name: str,
    contract_version: str,
    contact_id: str | None,
    contract_json: dict[str, Any],
) -> None:
    """Register the original contract payload before GitHub processing begins."""
    query = """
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

    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                query,
                (
                    request_id,
                    contract_id,
                    contract_name,
                    contract_version,
                    contact_id,
                    Jsonb(contract_json),
                ),
            )


def update_contract_pr(
    request_id: str,
    pr_number: int,
    pr_url: str,
) -> None:
    """Save GitHub PR details and move the registry record to PR_CREATED."""
    query = """
        UPDATE metadata_control.contract_registry
        SET
            pr_number = %s,
            pr_url = %s,
            pr_status = 'PR_CREATED'
        WHERE request_id = %s
    """

    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(query, (pr_number, pr_url, request_id))
            if cursor.rowcount == 0:
                raise ValueError(f"No contract registry record found for {request_id}.")


def update_contract_status(request_id: str, status: str) -> None:
    """Update a contract lifecycle status after an asynchronous processing event."""
    allowed_statuses = {
        "RECEIVED",
        "PR_CREATED",
        "VALIDATED",
        "FAILED",
        "MERGED",
    }
    if status not in allowed_statuses:
        raise ValueError(f"Unsupported contract status: {status}")

    query = """
        UPDATE metadata_control.contract_registry
        SET pr_status = %s
        WHERE request_id = %s
    """

    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(query, (status, request_id))
            if cursor.rowcount == 0:
                raise ValueError(f"No contract registry record found for {request_id}.")
