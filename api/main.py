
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

from services.metadata_repository import (
    create_contract_record,
    update_contract_pr,
    update_contract_status,
    log_contract_event,
)


logger = logging.getLogger("uvicorn.error")

BASE_BRANCH = "dev"
CONTRACT_DIRECTORY = "input/contracts"

app = FastAPI(
    title="Metadata Control Plane",
    description="Automated ingestion contract management",
    version="1.0.0",
)


def _safe_slug(value: str) -> str:
    """Convert an identifier into a safe branch/file-name segment."""
    slug = re.sub(r"[^a-zA-Z0-9-]+", "-", value).strip("-").lower()

    if not slug:
        raise HTTPException(
            status_code=422,
            detail="Contract identifier must contain letters or numbers.",
        )

    return slug[:70].rstrip("-")


def _get_contract_metadata(contract: dict[str, Any]) -> dict[str, Any]:
    """
    Recognize both supported contract structures.

    Legacy:
      request_id, table_name, catalog, schema, table_format, columns

    Versioned:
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
            raise HTTPException(
                status_code=422,
                detail="'table_name' cannot be empty.",
            )

        request_id = str(
            contract.get("request_id")
            or f"{_safe_slug(table_name)}-{uuid4().hex[:8]}"
        )

        contract_kind = "legacy"
        contract_identifier = table_name
        contract_id = str(contract.get("contract_id") or table_name)
        version = str(contract.get("version", "unspecified"))

        contact_value = contract.get("contact_id") or contract.get("contact")
        contact_id = str(contact_value).strip() if contact_value else None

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

        ownership = contract.get("ownership") or {}

        contact_value = (
            ownership.get("contact")
            if isinstance(ownership, dict)
            else None
        )

        contact_id = str(
            contract.get("contact_id") or contact_value or ""
        ).strip() or None

        table_name = contract_id.rsplit(".", 1)[-1]
        contract_identifier = contract_id.replace(".", "_")

        request_id = (
            f"{_safe_slug(contract_identifier)}-"
            f"{_safe_slug(version)}-{uuid4().hex[:8]}"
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
        raise HTTPException(
            status_code=422,
            detail="Unable to determine table name.",
        )

    return {
        "request_id": request_id,
        "table_name": table_name,
        "contract_kind": contract_kind,
        "contract_identifier": contract_identifier,
        "contract_id": contract_id,
        "contact_id": contact_id,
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

    logger.info("=" * 68)
    logger.info("METADATA CONTROL PLANE | New contract submission received")

    try:

        # STEP 1: Recognize the incoming contract.
        metadata = _get_contract_metadata(contract)

        request_id = metadata["request_id"]
        table_name = metadata["table_name"]
        contract_kind = metadata["contract_kind"]

        logger.info(
            "[1/5] Contract recognized | request_id=%s | type=%s",
            request_id,
            contract_kind,
        )

        logger.info("Target table(s): %s", metadata["target_description"])

        # STEP 2: Register contract in PostgreSQL.
        try:
            create_contract_record(
                request_id=request_id,
                contract_id=metadata["contract_id"],
                contract_name=table_name,
                contract_version=metadata["version"],
                contact_id=metadata["contact_id"],
                contract_json=contract,
            )

            logger.info(
                "[2/5] SUCCESS | Contract registered | request_id=%s",
                request_id,
            )

        except Exception as error:
            logger.exception("PostgreSQL registration failed.")

            raise HTTPException(
                status_code=503,
                detail=(
                    "Contract was not submitted to GitHub because PostgreSQL "
                    "metadata registration failed. Check API terminal logs."
                ),
            ) from error

        # STEP 3: Generate unique branch and contract filename.
        if contract_kind == "legacy":
            file_stem = _safe_slug(table_name)
        else:
            file_stem = _safe_slug(metadata["contract_identifier"])

        safe_request_id = _safe_slug(request_id)

        branch_name = f"feature/contract-{safe_request_id}"

        # Dynamic filename: table name + unique request ID.
        file_path = (
            f"{CONTRACT_DIRECTORY}/"
            f"{file_stem}-{safe_request_id}.json"
        )

        try:

            # STEP 4: Create a separate GitHub branch for this contract.
            logger.info(
                "[3/5] Creating branch '%s' from '%s'",
                branch_name,
                BASE_BRANCH,
            )

            create_branch(
                branch_name=branch_name,
                base_branch=BASE_BRANCH,
            )

            log_contract_event(
                request_id=request_id,
                source="FASTAPI",
                event_type="GITHUB_BRANCH_CREATED",
                message=f"GitHub branch '{branch_name}' created.",
                status="SUCCESS",
                event_data={
                    "branch_name": branch_name,
                    "base_branch": BASE_BRANCH,
                },
            )

            logger.info("[3/5] SUCCESS | Branch created")

            # STEP 5: Upload the submitted JSON to the new branch.
            logger.info("[4/5] Uploading contract: %s", file_path)

            upload_contract(
                branch_name=branch_name,
                file_path=file_path,
                contract=contract,
            )

            log_contract_event(
                request_id=request_id,
                source="FASTAPI",
                event_type="CONTRACT_JSON_UPLOADED",
                message=f"Contract JSON uploaded to '{file_path}'.",
                status="SUCCESS",
                event_data={
                    "file_path": file_path,
                    "branch_name": branch_name,
                },
            )

            logger.info("[4/5] SUCCESS | Contract uploaded")

            # STEP 6: Create a separate PR targeting dev.
            logger.info(
                "[5/5] Creating Pull Request | head=%s | base=%s",
                branch_name,
                BASE_BRANCH,
            )

            pr_result = create_pull_request(
                title=(
                    f"Add ingestion contract: "
                    f"{table_name} ({metadata['version']})"
                ),
                body=(
                    "## Ingestion contract submission\n\n"
                    f"- Request ID: {request_id}\n"
                    f"- Contract type: {contract_kind}\n"
                    f"- Contract identifier: {metadata['contract_identifier']}\n"
                    f"- Version: {metadata['version']}\n"
                    f"- Target table(s): {metadata['target_description']}\n"
                    f"- Contract file: `{file_path}`\n\n"
                    "GitHub Actions will validate this submitted contract "
                    "and generate the corresponding DDL artifact. "
                    "Please review the checks and artifact before merging."
                ),
                head=branch_name,
                base=BASE_BRANCH,
            )

            if not pr_result:
                raise RuntimeError(
                    "GitHub did not return a Pull Request result."
                )

            pr_number = pr_result.get("number")
            pr_url = pr_result.get("html_url")

            if not pr_number or not pr_url:
                raise RuntimeError(
                    "GitHub PR response did not include PR number and URL."
                )

            logger.info(
                "[5/5] SUCCESS | Pull Request #%s created",
                pr_number,
            )

        except Exception as error:

            # Mark failed submission in PostgreSQL.
            try:
                update_contract_status(request_id, "FAILED")
            except Exception:
                logger.exception(
                    "Unable to mark contract FAILED in PostgreSQL."
                )

            logger.exception(
                "GitHub contract submission failed | request_id=%s",
                request_id,
            )

            raise HTTPException(
                status_code=502,
                detail=(
                    "PostgreSQL registered the contract, but GitHub submission "
                    "failed. Check API terminal logs."
                ),
            ) from error

        # STEP 7: Update PostgreSQL with PR details.
        try:
            update_contract_pr(
                request_id=request_id,
                pr_number=pr_number,
                pr_url=pr_url,
            )

            registry_status = "PR_CREATED"

        except Exception:
            registry_status = "UPDATE_FAILED"

            logger.exception(
                "PR created but PostgreSQL PR details could not be updated."
            )

        logger.info("Contract submission completed successfully.")
        logger.info("=" * 68)

        response_status = (
            "SUCCESS"
            if registry_status == "PR_CREATED"
            else "PARTIAL_SUCCESS"
        )

        response_message = (
            "Contract registered, uploaded and Pull Request created."
            if registry_status == "PR_CREATED"
            else (
                "GitHub Pull Request created, but PostgreSQL PR details "
                "could not be updated."
            )
        )

        return {
            "status": response_status,
            "message": response_message,
            "request_id": request_id,
            "contract_kind": contract_kind,
            "contract_identifier": metadata["contract_identifier"],
            "contract_id": metadata["contract_id"],
            "contact_id": metadata["contact_id"],
            "table_name": table_name,
            "contract_file": file_path,
            "branch_name": branch_name,
            "pr_number": pr_number,
            "pr_url": pr_url,
            "registry_status": registry_status,
        }

    except HTTPException:
        raise

    except Exception as error:
        logger.exception("Unexpected contract submission failure.")

        raise HTTPException(
            status_code=500,
            detail=(
                "Unexpected contract submission failure. "
                "Check API terminal logs."
            ),
        ) from error
