import argparse
import json
import re
from pathlib import Path
from typing import Any


PROJECT_DIR = Path(__file__).resolve().parent.parent
INPUT_DIR = PROJECT_DIR / "input"

# Primitive types used by the legacy contract.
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
DECIMAL_PATTERN = re.compile(r"^DECIMAL\s*\(\s*(\d+)\s*,\s*(\d+)\s*\)$", re.IGNORECASE)


def validate_identifier(value: Any, label: str) -> str:
    if not isinstance(value, str) or not IDENTIFIER_PATTERN.fullmatch(value):
        raise ValueError(
            f"{label} must be a valid SQL identifier; received {value!r}"
        )
    return value


def validate_data_type(value: Any, label: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{label} must be a string")

    normalized = value.strip().upper()
    if normalized in ALLOWED_SIMPLE_TYPES:
        return normalized

    decimal_match = DECIMAL_PATTERN.fullmatch(normalized)
    if decimal_match:
        precision = int(decimal_match.group(1))
        scale = int(decimal_match.group(2))
        if 1 <= precision <= 38 and 0 <= scale <= precision:
            return f"DECIMAL({precision},{scale})"

    raise ValueError(
        f"{label} has unsupported data type {value!r}. "
        "Supported types include STRING, INT, BIGINT, DATE, TIMESTAMP "
        "and DECIMAL(precision,scale) with precision up to 38."
    )


def validate_columns(columns: Any, section_name: str) -> dict[str, dict[str, Any]]:
    if not isinstance(columns, list) or not columns:
        raise ValueError(f"{section_name}.columns must be a non-empty array")

    normalized_columns: dict[str, dict[str, Any]] = {}

    for index, column in enumerate(columns):
        label = f"{section_name}.columns[{index}]"
        if not isinstance(column, dict):
            raise ValueError(f"{label} must be an object")

        name = validate_identifier(column.get("name"), f"{label}.name")
        key = name.lower()
        if key in normalized_columns:
            raise ValueError(f"{section_name} contains duplicate column {name!r}")

        data_type = validate_data_type(
            column.get("data_type", column.get("type")),
            f"{label}.data_type/type",
        )

        normalized_columns[key] = {
            "name": name,
            "type": data_type,
            "definition": column,
        }

    return normalized_columns


def validate_legacy_contract(contract: dict[str, Any]) -> dict[str, Any]:
    required_fields = (
        "request_id",
        "table_name",
        "catalog",
        "schema",
        "table_format",
        "columns",
    )
    missing = [field for field in required_fields if field not in contract]
    if missing:
        raise ValueError(f"Legacy contract is missing required fields: {missing}")

    for field in ("request_id", "table_name", "catalog", "schema"):
        if not isinstance(contract[field], str) or not contract[field].strip():
            raise ValueError(f"{field} must be a non-empty string")

    for field in ("table_name", "catalog", "schema"):
        validate_identifier(contract[field], field)

    table_format = str(contract["table_format"]).upper()
    if table_format != "ICEBERG":
        raise ValueError("Legacy contract table_format must be ICEBERG")

    columns = validate_columns(contract["columns"], "legacy")
    for index, column in enumerate(contract["columns"]):
        nullable = column.get("nullable", True)
        if not isinstance(nullable, bool):
            raise ValueError(f"legacy.columns[{index}].nullable must be boolean")

    return {
        "status": "VALID",
        "contract_kind": "legacy",
        "contract_identifier": contract["table_name"],
        "version": str(contract.get("version", "unspecified")),
        "table_name": contract["table_name"],
        "source_column_count": len(columns),
        "curated_column_count": 0,
        "target_count": 1,
    }


def validate_source_metadata(source: Any) -> None:
    if not isinstance(source, dict):
        raise ValueError("source must be an object")

    origin = source.get("origin")
    current = source.get("current")
    if not isinstance(origin, dict):
        raise ValueError("source.origin must be an object")
    if not isinstance(current, dict):
        raise ValueError("source.current must be an object")

    for field in ("system", "schema", "table"):
        if not isinstance(origin.get(field), str) or not origin[field].strip():
            raise ValueError(f"source.origin.{field} must be a non-empty string")

    for field in ("type", "load", "connection"):
        if not isinstance(current.get(field), str) or not current[field].strip():
            raise ValueError(f"source.current.{field} must be a non-empty string")

    config = current.get("config")
    if not isinstance(config, dict):
        raise ValueError("source.current.config must be an object")
    for field in ("topic", "format"):
        if not isinstance(config.get(field), str) or not config[field].strip():
            raise ValueError(
                f"source.current.config.{field} must be a non-empty string"
            )


def validate_versioned_contract(contract: dict[str, Any]) -> dict[str, Any]:
    required_fields = (
        "spec_version",
        "id",
        "version",
        "status",
        "engine",
        "ownership",
        "source",
        "source_schema",
        "curated_schema",
        "quality",
        "write",
        "targets",
        "run",
    )
    missing = [field for field in required_fields if field not in contract]
    if missing:
        raise ValueError(f"Versioned contract is missing required fields: {missing}")

    for field in ("spec_version", "id", "version", "status", "engine"):
        if not isinstance(contract[field], str) or not contract[field].strip():
            raise ValueError(f"{field} must be a non-empty string")

    if contract["status"].lower() not in {"active", "inactive", "deprecated"}:
        raise ValueError("status must be active, inactive or deprecated")
    if contract["engine"].lower() != "databricks":
        raise ValueError("This POC currently supports engine='databricks'")

    ownership = contract["ownership"]
    if not isinstance(ownership, dict):
        raise ValueError("ownership must be an object")
    if not isinstance(ownership.get("contact"), str) or not ownership["contact"].strip():
        raise ValueError("ownership.contact must be a non-empty string")

    validate_source_metadata(contract["source"])

    source_schema = contract["source_schema"]
    curated_schema = contract["curated_schema"]
    if not isinstance(source_schema, dict) or not isinstance(curated_schema, dict):
        raise ValueError("source_schema and curated_schema must be objects")

    source_columns = validate_columns(
        source_schema.get("columns"), "source_schema"
    )
    curated_columns = validate_columns(
        curated_schema.get("columns"), "curated_schema"
    )

    for index, column in enumerate(source_schema["columns"]):
        required = column.get("required")
        if not isinstance(required, bool):
            raise ValueError(
                f"source_schema.columns[{index}].required must be boolean"
            )

    source_names = set(source_columns)
    curated_names = set(curated_columns)

    for index, column in enumerate(curated_schema["columns"]):
        sources = column.get("from")
        if not isinstance(sources, list) or not sources:
            raise ValueError(
                f"curated_schema.columns[{index}].from must be a non-empty array"
            )
        for source_name in sources:
            if not isinstance(source_name, str) or source_name.lower() not in source_names:
                raise ValueError(
                    f"curated_schema.columns[{index}] references unknown source "
                    f"column {source_name!r}"
                )

        transform = column.get("transform")
        if transform is not None:
            if not isinstance(transform, dict):
                raise ValueError(
                    f"curated_schema.columns[{index}].transform must be an object"
                )
            if transform.get("type") != "expression":
                raise ValueError(
                    f"curated_schema.columns[{index}] supports transform.type='expression'"
                )
            config = transform.get("config")
            if not isinstance(config, dict) or not isinstance(config.get("expr"), str) or not config["expr"].strip():
                raise ValueError(
                    f"curated_schema.columns[{index}].transform.config.expr "
                    "must be a non-empty string"
                )

    quality = contract["quality"]
    if not isinstance(quality, dict):
        raise ValueError("quality must be an object")
    rules = quality.get("rules", [])
    if not isinstance(rules, list):
        raise ValueError("quality.rules must be an array")

    rule_ids: set[str] = set()
    for index, rule in enumerate(rules):
        label = f"quality.rules[{index}]"
        if not isinstance(rule, dict):
            raise ValueError(f"{label} must be an object")
        rule_id = rule.get("id")
        if not isinstance(rule_id, str) or not rule_id.strip():
            raise ValueError(f"{label}.id must be a non-empty string")
        if rule_id in rule_ids:
            raise ValueError(f"Duplicate quality rule id: {rule_id}")
        rule_ids.add(rule_id)

        rule_type = rule.get("type")
        if rule_type not in {"in_set", "condition"}:
            raise ValueError(f"{label}.type must be in_set or condition")
        if rule.get("on_fail") not in {"warn", "quarantine", "fail"}:
            raise ValueError(f"{label}.on_fail must be warn, quarantine or fail")

        rule_columns = rule.get("columns")
        if not isinstance(rule_columns, list) or not rule_columns:
            raise ValueError(f"{label}.columns must be a non-empty array")
        for name in rule_columns:
            if not isinstance(name, str) or name.lower() not in curated_names:
                raise ValueError(f"{label} references unknown curated column {name!r}")

        config = rule.get("config")
        if not isinstance(config, dict):
            raise ValueError(f"{label}.config must be an object")
        if rule_type == "in_set":
            if not isinstance(config.get("values"), list) or not config["values"]:
                raise ValueError(f"{label}.config.values must be a non-empty array")
        if rule_type == "condition":
            if not isinstance(config.get("expr"), str) or not config["expr"].strip():
                raise ValueError(f"{label}.config.expr must be a non-empty string")

    quarantine_limit = quality.get("quarantine_limit")
    if quarantine_limit is not None:
        if not isinstance(quarantine_limit, dict):
            raise ValueError("quality.quarantine_limit must be an object")
        max_percent = quarantine_limit.get("max_percent")
        if not isinstance(max_percent, (int, float)) or not 0 <= max_percent <= 100:
            raise ValueError("quality.quarantine_limit.max_percent must be between 0 and 100")
        if quarantine_limit.get("on_breach") not in {"warn", "fail"}:
            raise ValueError("quality.quarantine_limit.on_breach must be warn or fail")

    write = contract["write"]
    if not isinstance(write, dict) or write.get("type") != "merge":
        raise ValueError("write must be an object with type='merge'")
    write_config = write.get("config")
    if not isinstance(write_config, dict):
        raise ValueError("write.config must be an object")

    keys = write_config.get("key")
    sequence_by = write_config.get("sequence_by")
    op_column = write_config.get("op_column")
    if not isinstance(keys, list) or not keys:
        raise ValueError("write.config.key must be a non-empty array")
    if not isinstance(sequence_by, list) or not sequence_by:
        raise ValueError("write.config.sequence_by must be a non-empty array")

    for name in keys + sequence_by + [op_column]:
        if not isinstance(name, str) or name.lower() not in curated_names:
            raise ValueError(f"write configuration references unknown curated column {name!r}")

    if write_config.get("deletes") not in {"tombstone", "hard_delete", "ignore"}:
        raise ValueError("write.config.deletes has an unsupported value")
    if write_config.get("truncates") not in {"fail", "ignore", "allow"}:
        raise ValueError("write.config.truncates has an unsupported value")

    targets = contract["targets"]
    if not isinstance(targets, list) or not targets:
        raise ValueError("targets must be a non-empty array")

    target_tables: set[str] = set()
    for index, target in enumerate(targets):
        label = f"targets[{index}]"
        if not isinstance(target, dict):
            raise ValueError(f"{label} must be an object")
        if target.get("type") != "databricks_iceberg":
            raise ValueError(f"{label}.type must be databricks_iceberg")
        table = target.get("table")
        if not isinstance(table, str) or len(table.split(".")) < 2:
            raise ValueError(f"{label}.table must be a qualified table name")
        for part in table.split("."):
            validate_identifier(part, f"{label}.table component")
        normalized_table = table.lower()
        if normalized_table in target_tables:
            raise ValueError(f"Duplicate target table: {table}")
        target_tables.add(normalized_table)
        if not isinstance(target.get("config", {}), dict):
            raise ValueError(f"{label}.config must be an object")

    run = contract["run"]
    if not isinstance(run, dict) or not isinstance(run.get("group"), str) or not run["group"].strip():
        raise ValueError("run.group must be a non-empty string")

    return {
        "status": "VALID",
        "contract_kind": "versioned",
        "contract_identifier": contract["id"],
        "version": contract["version"],
        "table_name": contract["id"].rsplit(".", 1)[-1],
        "source_column_count": len(source_columns),
        "curated_column_count": len(curated_columns),
        "target_count": len(targets),
    }


def validate_contract(file_path: str | Path) -> dict[str, Any]:
    path = Path(file_path)
    if not path.is_absolute():
        path = PROJECT_DIR / path

    if not path.is_file():
        raise FileNotFoundError(f"Contract file not found: {path}")

    with path.open("r", encoding="utf-8") as file:
        contract = json.load(file)

    if not isinstance(contract, dict):
        raise ValueError("The contract root must be a JSON object")

    legacy_fields = {
        "request_id",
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
        result = validate_legacy_contract(contract)
    elif versioned_fields.issubset(contract):
        result = validate_versioned_contract(contract)
    else:
        raise ValueError(
            "Unrecognized contract structure. Expected the legacy customer "
            "contract or the versioned metadata contract."
        )

    result["file"] = str(path.relative_to(PROJECT_DIR))
    return result


def discover_contract_files() -> list[Path]:
    if not INPUT_DIR.exists():
        raise FileNotFoundError(f"Input directory not found: {INPUT_DIR}")
    files = sorted(INPUT_DIR.rglob("*.json"))
    if not files:
        raise FileNotFoundError(f"No JSON contract files found under {INPUT_DIR}")
    return files


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Validate legacy and versioned ingestion contracts."
    )
    parser.add_argument(
        "files",
        nargs="*",
        help="Specific JSON contract files. If omitted, all JSON files under input/ are validated.",
    )
    args = parser.parse_args()

    files = [Path(item) for item in args.files] if args.files else discover_contract_files()

    failed = False
    for file_path in files:
        try:
            result = validate_contract(file_path)
            print(
                f"VALID: {result['file']} | "
                f"type={result['contract_kind']} | "
                f"id={result['contract_identifier']} | "
                f"source_columns={result['source_column_count']} | "
                f"curated_columns={result['curated_column_count']} | "
                f"targets={result['target_count']}"
            )
        except Exception as error:
            failed = True
            print(f"INVALID: {file_path} | {error}")

    if failed:
        print("Contract validation failed.")
        return 1

    print(f"Contract validation succeeded for {len(files)} file(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
