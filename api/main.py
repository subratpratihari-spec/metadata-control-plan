
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from services.contract_validator import ALLOWED_TYPES


# Initialize FastAPI application
app = FastAPI(
    title="Metadata Control Plane",
    description="Automated Metadata and DDL Management",
    version="1.0.0"
)


# Column definition
class Column(BaseModel):
    name: str
    data_type: str
    nullable: bool = True


# Contract definition
class Contract(BaseModel):
    request_id: str
    table_name: str
    catalog: str
    schema_name: str = Field(alias="schema")
    table_format: str
    columns: list[Column]


# Health check
@app.get("/health")
def health_check():

    return {
        "status": "RUNNING",
        "message": "Metadata Control Plane is healthy"
    }


# Contract validation API
@app.post("/contracts")
def create_contract(contract: Contract):

    if contract.table_format.upper() != "ICEBERG":
        raise HTTPException(
            status_code=400,
            detail="Unsupported table format"
        )

    column_names = []

    for column in contract.columns:

        if column.data_type.upper() not in ALLOWED_TYPES:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid datatype: {column.data_type}"
            )

        if column.name in column_names:
            raise HTTPException(
                status_code=400,
                detail=f"Duplicate column: {column.name}"
            )

        column_names.append(column.name)

    return {
        "request_id": contract.request_id,
        "status": "VALIDATED",
        "table_name": contract.table_name,
        "column_count": len(column_names),
        "message": "Contract accepted successfully"
    }
