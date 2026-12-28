
import argparse
import json
import re
from pathlib import Path
from typing import Any


PROJECT_DIR = Path(__file__).resolve().parent.parent
INPUT_DIR = PROJECT_DIR / "input"
OUTPUT_DIR = PROJECT_DIR / "output"

ALLOWED_SIMPLE_TYPES = {
    "STRING",
    "BIGINT",
    "INT",
    "INTEGER",
    "SMALLINT",
    "TINYINT",
    "DOUBLE",
    "FLOAT",
    "BOOLEAN",
    "DATE",
    "TIMESTAMP",
    "BINARY",
}

IDENTIFIER_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
DECIMAL_PATTERN = re.compile(
    r"^DECIMAL\s*\(\s*(\d+)\s*,\s*(\d+)\s*\)$",
    re.IGNORECASE,
)


def validate_identifier(value: Any, label: str) -> str:
    if not isinstance(value, str) or not IDENTIFIER_PATTERN.fullmatch(value):
        raise ValueError(
            f"{label} must be a valid SQL identifier; received {value!r}"
        )
    return value


def normalize_data_type(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("Column data type must be a string")

    normalized = value.strip().upper()

    if normalized in ALLOWED_SIMPLE_TYPES:
        return normalized

    decimal_match = DECIMAL_PATTERN.fullmatch(normalized)

    if decimal_match:
        precision = int(decimal_match.group(1))
        scale = int(decimal_match.group(2))

        if 1 <= precision <= 38 and 0 <= scale <= precision:
            return f"DECIMAL({precision},{scale})"

    raise ValueError(f"Unsupported SQL data type: {value!r}")


def _column_definitions(
    columns: list[dict[str, Any]],
    required_by_source: dict[str, bool] | None = None,
) -> list[str]:

    if not isinstance(columns, list) or not columns:
        raise ValueError(
            "The table schema must contain at least one column"
        )

    definitions: list[str] = []
    seen_names: set[str] = set()

    for index, column in enumerate(columns):

        if not isinstance(column, dict):
            raise ValueError(
                f"Column at index {index} must be an object"
            )

        name = validate_identifier(
            column.get("name"),
            f"columns[{index}].name"
        )

        normalized_name = name.lower()

        if normalized_name in seen_names:
            raise ValueError(f"Duplicate column name: {name}")

        seen_names.add(normalized_name)

        type_value = column.get(
            "data_type",
            column.get("type")
        )

        data_type = normalize_data_type(type_value)

        if "nullable" in column:

            nullable = column["nullable"]

            if not isinstance(nullable, bool):
                raise ValueError(
                    f"Column {name}.nullable must be boolean"
                )

            is_required = not nullable

        elif required_by_source is not None:

            source_names = column.get("from", [])

            if not isinstance(source_names, list) or not source_names:
                raise ValueError(
                    f"Curated column {name}.from must be a non-empty array"
                )

            is_required = all(
                required_by_source.get(
                    str(source_name).lower(),
                    False
                )
                for source_name in source_names
            )

        else:
            is_required = False

        null_constraint = " NOT NULL" if is_required else ""

        definitions.append(
            f"    {name} {data_type}{null_constraint}"
        )

    return definitions


def _render_create_table(
    table_name: str,
    columns: list[str]
) -> str:

    parts = table_name.split(".")

    if len(parts) not in (2, 3):
        raise ValueError(
            f"Target table must be schema.table or "
            f"catalog.schema.table: {table_name}"
        )

    for index, part in enumerate(parts):
        validate_identifier(
            part,
            f"table name component {index + 1}"
        )

    # Idempotent Iceberg table creation
    return (
        f"CREATE TABLE IF NOT EXISTS {'.'.join(parts)} (\n"
        + ",\n".join(columns)
        + "\n)\nUSING ICEBERG;"
    )


def _legacy_ddl_outputs(
    contract: dict[str, Any]
) -> list[tuple[str, str]]:

    required_fields = (
        "table_name",
        "catalog",
        "schema",
        "table_format",
        "columns",
    )

    missing = [
        field
        for field in required_fields
        if field not in contract
    ]

    if missing:
        raise ValueError(
            f"Legacy contract is missing required fields: {missing}"
        )

    if str(contract["table_format"]).upper() != "ICEBERG":
        raise ValueError(
            "Only ICEBERG table format is supported"
        )

    catalog = validate_identifier(
        contract["catalog"],
        "catalog"
    )

    schema_name = validate_identifier(
        contract["schema"],
        "schema"
    )

    table_name = validate_identifier(
        contract["table_name"],
        "table_name"
    )

    full_table_name = (
        f"{catalog}.{schema_name}.{table_name}"
    )

    definitions = _column_definitions(
        contract["columns"]
    )

    ddl = _render_create_table(
        full_table_name,
        definitions
    )

    return [(f"{table_name}.sql", ddl)]


def _versioned_ddl_outputs(
    contract: dict[str, Any]
) -> list[tuple[str, str]]:

    curated_schema = contract.get("curated_schema")
    source_schema = contract.get("source_schema")

    write_config = (
        contract.get("write", {}).get("config", {})
    )

    targets = contract.get("targets")

    if (
        not isinstance(source_schema, dict)
        or not isinstance(curated_schema, dict)
    ):
        raise ValueError(
            "Versioned contract requires source_schema "
            "and curated_schema"
        )

    if not isinstance(write_config, dict):
        raise ValueError(
            "Versioned contract write.config must be an object"
        )

    if not isinstance(targets, list) or not targets:
        raise ValueError(
            "Versioned contract must contain at least one target"
        )

    source_columns = source_schema.get("columns")

    if not isinstance(source_columns, list) or not source_columns:
        raise ValueError(
            "source_schema.columns must be a non-empty array"
        )

    required_by_source: dict[str, bool] = {}

    for index, column in enumerate(source_columns):

        if not isinstance(column, dict):
            raise ValueError(
                f"source_schema.columns[{index}] must be an object"
            )

        source_name = validate_identifier(
            column.get("name"),
            f"source_schema.columns[{index}].name"
        )

        required = column.get("required")

        if not isinstance(required, bool):
            raise ValueError(
                f"source_schema.columns[{index}].required "
                "must be boolean"
            )

        normalize_data_type(column.get("type"))

        key = source_name.lower()

        if key in required_by_source:
            raise ValueError(
                f"Duplicate source column: {source_name}"
            )

        required_by_source[key] = required

    curated_columns = curated_schema.get("columns")

    if not isinstance(curated_columns, list) or not curated_columns:
        raise ValueError(
            "curated_schema.columns must be a non-empty array"
        )

    stage = contract.get("write", {}).get("stage")

    matching_targets = [
        target
        for target in targets
        if (
            isinstance(target, dict)
            and target.get("stage") == stage
        )
    ]

    if not matching_targets:
        raise ValueError(
            f"No target found for write stage {stage!r}"
        )

    definitions = _column_definitions(
        curated_columns,
        required_by_source=required_by_source
    )

    outputs: list[tuple[str, str]] = []
    used_filenames: set[str] = set()

    for index, target in enumerate(matching_targets):

        if target.get("type") != "databricks_iceberg":
            raise ValueError(
                f"targets[{index}].type must be "
                "'databricks_iceberg'"
            )

        table_name = target.get("table")

        if not isinstance(table_name, str):
            raise ValueError(
                f"targets[{index}].table must be a string"
            )

        ddl = _render_create_table(
            table_name,
            definitions
        )

        filename = (
            "__".join(table_name.split(".")) + ".sql"
        )

        if filename in used_filenames:
            raise ValueError(
                f"Duplicate generated DDL filename: {filename}"
            )

        used_filenames.add(filename)

        outputs.append((filename, ddl))

    return outputs


def generate_ddl_outputs(
    contract: dict[str, Any]
) -> list[tuple[str, str]]:
    """
    Return (filename, DDL) pairs for either
    legacy or versioned contract structures.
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
        return _legacy_ddl_outputs(contract)

    if versioned_fields.issubset(contract):
        return _versioned_ddl_outputs(contract)

    raise ValueError(
        "Unrecognized contract structure; cannot generate DDL"
    )


def generate_ddl(
    contract: dict[str, Any]
) -> str:
    """
    Backward-compatible helper returning DDL
    for a single-target contract.
    """

    outputs = generate_ddl_outputs(contract)

    if len(outputs) != 1:
        raise ValueError(
            "This contract has multiple DDL targets. "
            "Use generate_ddl_outputs()."
        )

    return outputs[0][1]


def discover_contract_files() -> list[Path]:

    files = sorted(INPUT_DIR.rglob("*.json"))

    if not files:
        raise FileNotFoundError(
            f"No JSON contract files found under {INPUT_DIR}"
        )

    return files


def main() -> int:

    parser = argparse.ArgumentParser(
        description=(
            "Generate Iceberg DDL for legacy "
            "and versioned ingestion contracts."
        )
    )

    parser.add_argument(
        "files",
        nargs="*",
        help=(
            "Specific JSON contract files. "
            "If omitted, all JSON files under input/ are processed."
        ),
    )

    args = parser.parse_args()

    contract_files = (
        [
            (
                Path(item)
                if Path(item).is_absolute()
                else PROJECT_DIR / item
            )
            for item in args.files
        ]
        if args.files
        else discover_contract_files()
    )

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    failed = False

    for contract_file in contract_files:

        try:

            if not contract_file.is_file():
                raise FileNotFoundError(
                    f"Contract file not found: {contract_file}"
                )

            with contract_file.open(
                "r",
                encoding="utf-8"
            ) as file:
                contract = json.load(file)

            if not isinstance(contract, dict):
                raise ValueError(
                    "Contract root must be a JSON object"
                )

            outputs = generate_ddl_outputs(contract)

            for filename, ddl in outputs:

                output_file = OUTPUT_DIR / filename

                output_file.write_text(
                    ddl + "\n",
                    encoding="utf-8"
                )

                print(
                    f"DDL generated: "
                    f"{output_file.relative_to(PROJECT_DIR)}"
                )

                print(ddl)
                print()

        except Exception as error:

            failed = True

            print(
                f"DDL generation failed for "
                f"{contract_file}: {error}"
            )

    if failed:
        print(
            "DDL generation failed for one or more contract files."
        )
        return 1

    print(
        f"DDL generation succeeded for "
        f"{len(contract_files)} contract file(s)."
    )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
