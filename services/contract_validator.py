
import json


# Supported data types
ALLOWED_TYPES = {
    "STRING",
    "BIGINT",
    "INT",
    "DOUBLE",
    "BOOLEAN",
    "DATE",
    "TIMESTAMP"
}


def validate_contract(file_path):

    # Step 1: Read JSON file
    with open(file_path, "r") as file:
        contract = json.load(file)

    # Step 2: Validate mandatory attributes
    required_fields = [
        "request_id",
        "table_name",
        "catalog",
        "schema",
        "table_format",
        "columns"
    ]

    for field in required_fields:
        if field not in contract:
            raise ValueError(f"Missing field: {field}")

    # Step 3: Validate table format
    if contract["table_format"] != "ICEBERG":
        raise ValueError("Unsupported table format")

    # Step 4: Validate columns
    column_names = []

    for column in contract["columns"]:

        name = column["name"]
        dtype = column["data_type"].upper()

        # Check supported datatype
        if dtype not in ALLOWED_TYPES:
            raise ValueError(
                f"Invalid datatype: {dtype}"
            )

        # Check duplicate columns
        if name in column_names:
            raise ValueError(
                f"Duplicate column: {name}"
            )

        column_names.append(name)

    # Step 5: Return validation result
    return {
        "status": "VALID",
        "table_name": contract["table_name"],
        "column_count": len(column_names)
    }


# Execute validation
if __name__ == "__main__":

    result = validate_contract("input/customer.json")

    print(result)
