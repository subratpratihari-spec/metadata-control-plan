
import json
from pathlib import Path

# Project directory
BASE_DIR = Path(__file__).resolve().parent.parent

# Input and output paths
CONTRACT_FILE = BASE_DIR / "input" / "customer.json"
OUTPUT_DIR = BASE_DIR / "output"


def generate_ddl(contract):
    """Generate CREATE TABLE DDL from ingestion contract."""

    required_fields = [
        "table_name",
        "catalog",
        "schema",
        "table_format",
        "columns"
    ]

    for field in required_fields:
        if field not in contract:
            raise ValueError(f"Missing required field: {field}")

    if contract["table_format"].upper() != "ICEBERG":
        raise ValueError("Only ICEBERG table format is supported")

    table_name = contract["table_name"]
    catalog = contract["catalog"]
    schema_name = contract["schema"]

    # Basic identifier validation to avoid unsafe SQL identifiers
    identifiers = [catalog, schema_name, table_name]

    for identifier in identifiers:
        if not identifier.replace("_", "").isalnum():
            raise ValueError(f"Invalid SQL identifier: {identifier}")

    allowed_types = {
        "STRING", "BIGINT", "INT", "DOUBLE",
        "BOOLEAN", "DATE", "TIMESTAMP"
    }

    column_definitions = []
    column_names = set()

    for column in contract["columns"]:

        name = column["name"]
        data_type = column["data_type"].upper()
        nullable = column.get("nullable", True)

        if not name.replace("_", "").isalnum():
            raise ValueError(f"Invalid column name: {name}")

        if name.lower() in column_names:
            raise ValueError(f"Duplicate column: {name}")

        column_names.add(name.lower())

        if data_type not in allowed_types:
            raise ValueError(f"Unsupported datatype: {data_type}")

        null_constraint = "" if nullable else " NOT NULL"

        column_definitions.append(
            f"    {name} {data_type}{null_constraint}"
        )

    columns_sql = ",\n".join(column_definitions)

    ddl = (
        f"CREATE TABLE {catalog}.{schema_name}.{table_name} (\n"
        f"{columns_sql}\n"
        f")\nUSING ICEBERG;"
    )

    return ddl


def main():

    if not CONTRACT_FILE.exists():
        raise FileNotFoundError(
            f"Contract file not found: {CONTRACT_FILE}"
        )

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    with open(CONTRACT_FILE, "r", encoding="utf-8") as file:
        contract = json.load(file)

    ddl = generate_ddl(contract)

    output_file = OUTPUT_DIR / f"{contract['table_name']}.sql"

    with open(output_file, "w", encoding="utf-8") as file:
        file.write(ddl + "\n")

    print("DDL generated successfully!")
    print(f"Output file: {output_file}")
    print("\nGenerated SQL:\n")
    print(ddl)


if __name__ == "__main__":
    main()
