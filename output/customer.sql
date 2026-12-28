CREATE TABLE IF NOT EXISTS metadata_control_poc.bronze.customer (
    customer_id BIGINT NOT NULL,
    customer_name STRING,
    email STRING,
    created_date TIMESTAMP
)
USING ICEBERG;
