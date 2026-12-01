-- Configuration C: yearly range partitions of the fact table + materialized views
-- for the two heaviest aggregations (Q1 roll-up, Q2 cube).

CREATE TABLE dwh.fact_transaction_p (LIKE dwh.fact_transaction INCLUDING DEFAULTS)
PARTITION BY RANGE (date_key);
CREATE TABLE dwh.fact_transaction_p2015 PARTITION OF dwh.fact_transaction_p FOR VALUES FROM (20150101) TO (20160101);
CREATE TABLE dwh.fact_transaction_p2016 PARTITION OF dwh.fact_transaction_p FOR VALUES FROM (20160101) TO (20170101);
CREATE TABLE dwh.fact_transaction_p2017 PARTITION OF dwh.fact_transaction_p FOR VALUES FROM (20170101) TO (20180101);
CREATE TABLE dwh.fact_transaction_p2018 PARTITION OF dwh.fact_transaction_p FOR VALUES FROM (20180101) TO (20190101);
CREATE TABLE dwh.fact_transaction_p2019 PARTITION OF dwh.fact_transaction_p FOR VALUES FROM (20190101) TO (20200101);
INSERT INTO dwh.fact_transaction_p SELECT * FROM dwh.fact_transaction;

-- indexes on the parent are created on every partition automatically
CREATE INDEX ix_ftp_date_channel ON dwh.fact_transaction_p (date_key, channel_key) INCLUDE (is_fraud, amount);
CREATE INDEX ix_ftp_customer     ON dwh.fact_transaction_p (customer_sk);
CREATE INDEX ix_ftp_merchant     ON dwh.fact_transaction_p (merchant_sk);
CREATE INDEX ix_ftp_time         ON dwh.fact_transaction_p (time_key);

CREATE MATERIALIZED VIEW dwh.mv_fraud_by_month AS
SELECT d.year, d.quarter, d.month, COUNT(*) AS txn_count, SUM(f.is_fraud) AS fraud_count
FROM   dwh.fact_transaction f JOIN dwh.dim_date d ON d.date_key = f.date_key
GROUP  BY d.year, d.quarter, d.month;

CREATE MATERIALIZED VIEW dwh.mv_region_category_channel AS
SELECT l.region, m.mcc_category, c.channel_name, COUNT(*) AS txn_count, SUM(f.is_fraud) AS fraud_count
FROM   dwh.fact_transaction f
JOIN   dwh.dim_location l ON l.location_sk = f.location_sk
JOIN   dwh.dim_merchant m ON m.merchant_sk = f.merchant_sk
JOIN   dwh.dim_channel  c ON c.channel_key = f.channel_key
GROUP  BY l.region, m.mcc_category, c.channel_name;

ANALYZE;
