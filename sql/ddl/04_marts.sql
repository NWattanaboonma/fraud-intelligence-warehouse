-- Data mart layer: subject-oriented, pre-aggregated tables built from the star schema.
-- Run after the warehouse is loaded (.\run.ps1 marts, or the last step of .\run.ps1 pipeline).

DROP MATERIALIZED VIEW IF EXISTS mart.fraud_monthly;
DROP MATERIALIZED VIEW IF EXISTS mart.customer_risk_profile;
DROP MATERIALIZED VIEW IF EXISTS mart.merchant_risk;

CREATE MATERIALIZED VIEW mart.fraud_monthly AS
SELECT d.year,
       d.month,
       ch.channel_name                         AS channel,
       COALESCE(m.mcc_category, 'Unknown')     AS mcc_category,
       COALESCE(l.region, CASE WHEN f.is_foreign = 1 THEN 'Foreign' ELSE 'Online' END) AS region,
       COUNT(*)                                AS txn_count,
       SUM(f.is_fraud)                         AS fraud_count,
       SUM(f.is_fraud)::numeric / COUNT(*)     AS fraud_rate,
       SUM(f.amount)                           AS total_amount,
       COALESCE(SUM(f.amount) FILTER (WHERE f.is_fraud = 1), 0) AS fraud_amount,
       SUM(f.is_new_merchant)                  AS new_merchant_txn
FROM dwh.fact_transaction f
JOIN dwh.dim_date     d  ON d.date_key     = f.date_key
JOIN dwh.dim_channel  ch ON ch.channel_key = f.channel_key
JOIN dwh.dim_merchant m  ON m.merchant_sk  = f.merchant_sk
JOIN dwh.dim_location l  ON l.location_sk  = f.location_sk
GROUP BY 1, 2, 3, 4, 5;

CREATE INDEX ix_mart_fm_period ON mart.fraud_monthly (year, month);

CREATE MATERIALIZED VIEW mart.customer_risk_profile AS
WITH activity AS (
    SELECT c.user_id,
           COUNT(*)                                              AS txn_count,
           SUM(f.is_fraud)                                       AS fraud_count,
           SUM(f.amount)                                         AS total_amount,
           AVG(f.amount)                                         AS avg_amount,
           AVG(f.is_new_merchant::numeric)                       AS new_merchant_share,
           AVG(f.is_foreign::numeric)                            AS foreign_share,
           AVG(CASE WHEN ch.channel_name = 'Online' THEN 1.0 ELSE 0 END) AS online_share,
           AVG(f.distance_from_home_km)                          AS avg_distance_km,
           MAX(f.txn_count_24h)                                  AS max_txn_24h,
           MIN(f.date_key)                                       AS first_date_key,
           MAX(f.date_key)                                       AS last_date_key
    FROM dwh.fact_transaction f
    JOIN dwh.dim_customer c  ON c.customer_sk  = f.customer_sk
    JOIN dwh.dim_channel  ch ON ch.channel_key = f.channel_key
    GROUP BY c.user_id
)
SELECT a.*,
       cur.age_band,
       cur.spend_tier,
       cur.income_band,
       cur.state,
       (a.fraud_count > 0)::int AS ever_defrauded
FROM activity a
JOIN dwh.dim_customer cur ON cur.user_id = a.user_id AND cur.is_current = 1;

CREATE UNIQUE INDEX ix_mart_crp_user ON mart.customer_risk_profile (user_id);

CREATE MATERIALIZED VIEW mart.merchant_risk AS
SELECT m.merchant_sk,
       m.merchant_id,
       COALESCE(m.mcc_category, 'Unknown')      AS mcc_category,
       m.current_activity_level,
       COUNT(*)                                 AS txn_count,
       COUNT(DISTINCT f.customer_sk)            AS customers,
       SUM(f.is_fraud)                          AS fraud_count,
       SUM(f.is_fraud)::numeric / COUNT(*)      AS fraud_rate,
       AVG(f.is_foreign::numeric)               AS foreign_share,
       AVG(f.is_new_merchant::numeric)          AS first_visit_share,
       MIN(f.date_key)                          AS first_date_key,
       MAX(f.date_key)                          AS last_date_key
FROM dwh.fact_transaction f
JOIN dwh.dim_merchant m ON m.merchant_sk = f.merchant_sk
GROUP BY 1, 2, 3, 4;

CREATE UNIQUE INDEX ix_mart_mr_merchant ON mart.merchant_risk (merchant_sk);
CREATE INDEX ix_mart_mr_fraud ON mart.merchant_risk (fraud_count DESC);

COMMENT ON MATERIALIZED VIEW mart.fraud_monthly IS 'Fraud KPIs by month, channel, merchant category and region';
COMMENT ON MATERIALIZED VIEW mart.customer_risk_profile IS 'One row per customer: lifetime activity, risk behavior and current profile';
COMMENT ON MATERIALIZED VIEW mart.merchant_risk IS 'One row per merchant: volume, reach and fraud rate';

ANALYZE mart.fraud_monthly;
ANALYZE mart.customer_risk_profile;
ANALYZE mart.merchant_risk;
