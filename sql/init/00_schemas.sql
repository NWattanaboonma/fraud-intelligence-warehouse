-- Runs once when the Postgres container is first created.
-- Layered architecture from the proposal: raw -> staging -> dwh (star schema) -> mart
CREATE SCHEMA IF NOT EXISTS staging;   -- cleaned, typed, deduplicated, PII hashed
CREATE SCHEMA IF NOT EXISTS dwh;       -- star schema: dim_* and fact_*
CREATE SCHEMA IF NOT EXISTS mart;      -- materialized views / feature tables for mining

-- ETL audit log: one row per step, gives the before/after quality metrics
CREATE TABLE IF NOT EXISTS staging.etl_log (
    run_id        TEXT,
    step          TEXT,
    rows_in       BIGINT,
    rows_out      BIGINT,
    rows_rejected BIGINT,
    note          TEXT,
    started_at    TIMESTAMP,
    finished_at   TIMESTAMP
);
