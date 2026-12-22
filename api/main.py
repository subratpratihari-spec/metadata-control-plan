
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field, ConfigDict
from typing import List, Dict, Any
from datetime import datetime
import re

from services.github_pr_service import (
    create_branch,
    upload_contract,
    create_pull_request
)


app = FastAPI(
    title="Metadata Control Plane",
    description="Automated ingestion contract management",
    version="1.0.0"
)


# --------------------------------------------------
# 1. Contract Request Model
# --------------------------------------------------

class ContractRequest(BaseModel):

    model_config = ConfigDict(populate_by_name=True)

    request_id: str
    table_name: str
    catalog: str
    schema_name: str = Field(alias="schema")
    table_format: str
    source: Dict[str, Any]
    columns: List[Dict[str, Any]]


# --------------------------------------------------
# 2. Health Check API
# --------------------------------------------------

@app.get("/")
def health_check():

    return {
        "status": "SUCCESS",
        "message": "Metadata Control Plane API is running"
    }


# --------------------------------------------------
# 3. Receive Contract and Automate GitHub PR
# --------------------------------------------------

@app.post("/api/v1/contracts")
def receive_contract(contract: ContractRequest):

    try:

        # Convert Pydantic model into JSON dictionary
        contract_data = contract.model_dump(by_alias=True)

        request_id = contract_data["request_id"]
        table_name = contract_data["table_name"]

        # Create a unique branch name
        safe_request_id = re.sub(
            r"[^a-zA-Z0-9-]",
            "-",
            request_id
        )

        branch_name = f"feature/contract-{safe_request_id}"

        # Step 1: Create GitHub branch
        create_branch(
            branch_name=branch_name,
            base_branch="dev"
        )

        # Step 2: Upload contract JSON
        file_path = f"input/contracts/{table_name}.json"

        upload_contract(
            branch_name=branch_name,
            file_path=file_path,
            contract=contract_data
        )

        # Step 3: Create Pull Request
        pr_result = create_pull_request(
            title=f"Add ingestion contract: {table_name}",
            body=(
                f"## New ingestion contract\n\n"
                f"- Request ID: {request_id}\n"
                f"- Table: {table_name}\n"
                f"- Catalog: {contract_data['catalog']}\n"
                f"- Schema: {contract_data['schema']}\n"
                f"- Format: {contract_data['table_format']}\n\n"
                f"Please review the contract."
            ),
            head=branch_name,
            base="dev"
        )

        return {
            "status": "SUCCESS",
            "message": "Contract uploaded and Pull Request created",
            "request_id": request_id,
            "table_name": table_name,
            "branch_name": branch_name,
            "pr_number": pr_result["number"],
            "pr_url": pr_result["html_url"]
        }

    except Exception as error:

        raise HTTPException(
            status_code=500,
            detail=f"Contract processing failed: {str(error)}"
        )
