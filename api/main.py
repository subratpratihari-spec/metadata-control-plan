import logging
import re
from typing import Any
from uuid import uuid4

from fastapi import FastAPI, HTTPException

from services.github_pr_service import (
    create_branch,
    upload_contract,
    create_pull_request,
)


# Uvicorn error logger writes application messages to the API terminal.
logger = logging.getLogger("uvicorn.error")


BASE_BRANCH = "dev"
CONTRACT_DIRECTORY = "input/contracts"

app = FastAPI(
    title="Metadata Control Plane",
    description="Automated ingestion contract management",
    version="1.0.0",
)


def _safe_slug(value: str) -> str:
    """Convert an external identifier into a safe branch/file-name segment."""
    slug = re.sub(r"[^a-zA-Z0-9-]+", "-", value).strip("-").lower()
    if not slug:
        raise HTTPException(
            status_code=422,
            detail="Contract identifier must contain letters or numbers.",
        )
    return slug[:70].rstrip("-")


def _get_contract_metadata(contract: dict[str, Any]) -> dict[str, str]:
    """
    Recognize both supported contract envelopes.

    Legacy contract:
      request_id, table_name, catalog, schema, table_format, columns

    Versioned contract:
      spec_version, id, version, source_schema, curated_schema, targets
    """
    legacy_fields = {
        "table_name",
        "catalog",
        "schema",
        "table_format",
        "columns",
    }
    versioned_fields = {
        "spec_version",
        "id",
        "version",
        "source_schema",
        "curated_schema",
        "targets",
    }

    if legacy_fields.issubset(contract):
        if not isinstance(contract["columns"], list) or not contract["columns"]:
            raise HTTPException(
                status_code=422,
                detail="'columns' must be a non-empty array.",
            )

        table_name = str(contract["table_name"]).strip()
        if not table_name:
            raise HTTPException(status_code=422, detail="'table_name' cannot be empty.")

        request_id = str(
            contract.get("request_id") or f"{_safe_slug(table_name)}-{uuid4().hex[:8]}"
        )
        contract_kind = "legacy"
        contract_identifier = table_name
        version = str(contract.get("version", "unspecified"))
        target_description = (
            f"{contract['catalog']}.{contract['schema']}.{table_name}"
        )

    elif versioned_fields.issubset(contract):
        contract_id = str(contract["id"]).strip()
        version = str(contract["version"]).strip()
        targets = contract["targets"]

        if not contract_id or not version:
            raise HTTPException(
                status_code=422,
                detail="'id' and 'version' must be non-empty strings.",
            )
        if not isinstance(targets, list) or not targets:
            raise HTTPException(
                status_code=422,
                detail="'targets' must be a non-empty array.",
            )
        if not isinstance(contract["source_schema"], dict) or not isinstance(
            contract["source_schema"].get("columns"), list
        ):
            raise HTTPException(
                status_code=422,
                detail="'source_schema.columns' must be an array.",
            )
        if not isinstance(contract["curated_schema"], dict) or not isinstance(
            contract["curated_schema"].get("columns"), list
        ):
            raise HTTPException(
                status_code=422,
                detail="'curated_schema.columns' must be an array.",
            )

        target_tables = [
            str(target.get("table"))
            for target in targets
            if isinstance(target, dict) and target.get("table")
        ]
        if len(target_tables) != len(targets):
            raise HTTPException(
                status_code=422,
                detail="Every target must contain a non-empty 'table' value.",
            )

        table_name = contract_id.rsplit(".", 1)[-1]
        contract_identifier = contract_id.replace(".", "_")
        request_id = (
            f"{_safe_slug(contract_identifier)}-{_safe_slug(version)}-"
            f"{uuid4().hex[:8]}"
        )
        contract_kind = "versioned"
        target_description = ", ".join(target_tables)

    else:
        raise HTTPException(
            status_code=422,
            detail=(
                "Unsupported contract structure. Supply either the legacy "
                "customer contract fields or the versioned contract fields "
                "(spec_version, id, version, source_schema, curated_schema, targets)."
            ),
        )

    if not table_name:
        raise HTTPException(status_code=422, detail="Unable to determine table name.")

    return {
        "request_id": request_id,
        "table_name": table_name,
        "contract_kind": contract_kind,
        "contract_identifier": contract_identifier,
        "version": version,
        "target_description": target_description,
    }


@app.get("/")
def health_check():
    return {
        "status": "SUCCESS",
        "message": "Metadata Control Plane API is running",
    }


@app.post("/api/v1/contracts")
def receive_contract(contract: dict[str, Any]):
    """
    Accept a legacy or versioned ingestion contract, upload it to a new
    GitHub branch, and open a pull request against dev.

    Detailed schema validation and DDL generation are performed by
    GitHub Actions after the PR is created.
    """
    logger.info("=" * 68)
    logger.info("METADATA CONTROL PLANE | New contract submission received")

    try:
        # 1. Recognize the submitted contract before any GitHub operation.
        metadata = _get_contract_metadata(contract)

        request_id = metadata["request_id"]
        table_name = metadata["table_name"]
        contract_kind = metadata["contract_kind"]

        logger.info(
            "[1/4] Contract recognized | request_id=%s | type=%s | id=%s | version=%s",
            request_id,
            contract_kind,
            metadata["contract_identifier"],
            metadata["version"],
        )
        logger.info("Target table(s): %s", metadata["target_description"])

        if contract_kind == "legacy":
            file_stem = _safe_slug(table_name)
        else:
            file_stem = _safe_slug(metadata["contract_identifier"])

        branch_name = f"feature/contract-{_safe_slug(request_id)}"
        file_path = f"{CONTRACT_DIRECTORY}/{file_stem}.json"

        # 2. Create a GitHub feature branch from dev.
        logger.info(
            "[2/4] Creating GitHub branch '%s' from '%s'",
            branch_name,
            BASE_BRANCH,
        )
        create_branch(
            branch_name=branch_name,
            base_branch=BASE_BRANCH,
        )
        logger.info("[2/4] SUCCESS | GitHub branch created")

        # 3. Upload the exact submitted JSON.
        logger.info("[3/4] Uploading contract to '%s'", file_path)
        upload_contract(
            branch_name=branch_name,
            file_path=file_path,
            contract=contract,
        )
        logger.info("[3/4] SUCCESS | Contract JSON uploaded")

        # 4. Create the pull request against dev.
        logger.info(
            "[4/4] Creating Pull Request | head=%s | base=%s",
            branch_name,
            BASE_BRANCH,
        )
        pr_result = create_pull_request(
            title=f"Add ingestion contract: {table_name} ({metadata['version']})",
            body=(
                "## Ingestion contract submission\n\n"
                f"- Request ID: {request_id}\n"
                f"- Contract type: {contract_kind}\n"
                f"- Contract identifier: {metadata['contract_identifier']}\n"
                f"- Version: {metadata['version']}\n"
                f"- Target table(s): {metadata['target_description']}\n"
                f"- Contract file: \`{file_path}\`\n\n"
                "GitHub Actions will validate the submitted contract and "
                "generate a DDL artifact. Please review the checks and artifact."
            ),
            head=branch_name,
            base=BASE_BRANCH,
        )

        if not pr_result:
            raise RuntimeError("GitHub did not return a Pull Request result.")

        pr_number = pr_result.get("number")
        pr_url = pr_result.get("html_url")
        if not pr_number or not pr_url:
            raise RuntimeError(
                "GitHub PR response did not include the PR number and URL."
            )

        logger.info("[4/4] SUCCESS | Pull Request #%s created", pr_number)
        logger.info("Pull Request URL: %s", pr_url)
        logger.info("API submission completed successfully.")
        logger.info("GitHub Actions CI will now validate the PR.")
        logger.info("=" * 68)

        return {
            "status": "SUCCESS",
            "message": "Contract uploaded and Pull Request created.",
            "request_id": request_id,
            "contract_kind": contract_kind,
            "contract_identifier": metadata["contract_identifier"],
            "table_name": table_name,
            "contract_file": file_path,
            "branch_name": branch_name,
            "pr_number": pr_number,
            "pr_url": pr_url,
        }

    except HTTPException as error:
        logger.warning(
            "Contract rejected before GitHub submission | status=%s | detail=%s",
            error.status_code,
            error.detail,
        )
        logger.info("=" * 68)
        raise

    except Exception:
        # Do not print credentials or request headers in logs.
        logger.exception("Contract submission failed during GitHub processing.")
        logger.info("API submission failed.")
        logger.info("=" * 68)
        raise HTTPException(
            status_code=502,
            detail="Contract submission to GitHub failed. Check API terminal logs.",
        )
