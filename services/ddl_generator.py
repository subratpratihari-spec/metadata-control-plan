
import json


def generate_ddl(contract):

    catalog = contract["catalog"]
    schema = contract["schema"]
    table_name = contract["table_name"]
    table_format = contract["table_format"]

    columns = contract["columns"]

    column_definitions = []

    for column in columns:
        name = column["name"]
        data_type = column["data_type"].upper()

        nullable = column.get("nullable", True)

        definition = f"    {name} {data_type}"

        if not nullable:
            definition += " NOT NULL"

        column_definitions.append(definition)

    ddl = (
        f"CREATE TABLE {catalog}.{schema}.{table_name} (\n"
        + ",\n".join(column_definitions)
        + f"\n)\nUSING {table_format};"
    )

    return ddl


if __name__ == "__main__":

    with open("input/customer.json", "r") as file:
        contract = json.load(file)

    ddl = generate_ddl(contract)

    with open("output/customer.sql", "w") as file:
        file.write(ddl)

    print("DDL generated successfully!")
    print(ddl)
