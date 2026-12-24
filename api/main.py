import re
from typing import Any
from uuid import uuid4

from fastapi import FastAPI, HTTPException

from services.github_pr_service import (
    create_branch,
    upload_contract,
    create_pull_request,
)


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
    Accept a legacy or versioned ingestion contract, commit it to a new
    GitHub branch, and open a pull request against the dev branch.

    Detailed schema validation is performed by the CI workflow after the PR
    is created. The original submitted JSON is preserved without reshaping.
    """
    metadata = _get_contract_metadata(contract)

    request_id = metadata["request_id"]
    table_name = metadata["table_name"]
    contract_kind = metadata["contract_kind"]

    if contract_kind == "legacy":
        file_stem = _safe_slug(table_name)
    else:
        file_stem = _safe_slug(metadata["contract_identifier"])

    branch_name = f"feature/contract-{_safe_slug(request_id)}"
    file_path = f"{CONTRACT_DIRECTORY}/{file_stem}.json"

    try:
        # 1. Create a feature branch from dev.
        create_branch(
            branch_name=branch_name,
            base_branch=BASE_BRANCH,
        )

        # 2. Upload the exact submitted JSON contract.
        upload_contract(
            branch_name=branch_name,
            file_path=file_path,
            contract=contract,
        )

        # 3. Create a pull request against dev.
        pr_result = create_pull_request(
            title=f"Add ingestion contract: {table_name} ({metadata['version']})",
            body=(
                "## Ingestion contract submission\n\n"
                f"- Request ID: {request_id}\n"
                f"- Contract type: {contract_kind}\n"
                f"- Contract identifier: {metadata['contract_identifier']}\n"
                f"- Version: {metadata['version']}\n"
                f"- Target table(s): {metadata['target_description']}\n"
                f"- Contract file: `{file_path}`\n\n"
                "CI will validate the submitted contract and generate the "
                "corresponding DDL artifact. Please review before merging."
            ),
            head=branch_name,
            base=BASE_BRANCH,
        )

        if not pr_result:
            raise RuntimeError("GitHub did not return a Pull Request result.")

        return {
            "status": "SUCCESS",
            "message": "Contract uploaded and Pull Request created.",
            "request_id": request_id,
            "contract_kind": contract_kind,
            "contract_identifier": metadata["contract_identifier"],
            "table_name": table_name,
            "contract_file": file_path,
            "branch_name": branch_name,
            "pr_number": pr_result["number"],
            "pr_url": pr_result["html_url"],
        }

    except HTTPException:
        raise
    except Exception as error:
        raise HTTPException(
            status_code=502,
            detail=f"GitHub contract submission failed: {error}",
        ) from error
