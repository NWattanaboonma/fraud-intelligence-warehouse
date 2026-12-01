-- Return the warehouse to configuration A (no keys, no indexes, no partitions, no MVs).
-- Safe to run many times.
-- Data marts depend on the dwh tables, so they go first (the ETL then overwrites the tables).
DROP MATERIALIZED VIEW IF EXISTS mart.fraud_monthly;
DROP MATERIALIZED VIEW IF EXISTS mart.customer_risk_profile;
DROP MATERIALIZED VIEW IF EXISTS mart.merchant_risk;
DROP MATERIALIZED VIEW IF EXISTS dwh.mv_fraud_by_month;
DROP MATERIALIZED VIEW IF EXISTS dwh.mv_region_category_channel;
DROP TABLE IF EXISTS dwh.fact_transaction_p CASCADE;

ALTER TABLE IF EXISTS dwh.fact_transaction    DROP CONSTRAINT IF EXISTS fk_ft_date,
                                               DROP CONSTRAINT IF EXISTS fk_ft_time,
                                               DROP CONSTRAINT IF EXISTS fk_ft_customer,
                                               DROP CONSTRAINT IF EXISTS fk_ft_card,
                                               DROP CONSTRAINT IF EXISTS fk_ft_merchant,
                                               DROP CONSTRAINT IF EXISTS fk_ft_location,
                                               DROP CONSTRAINT IF EXISTS fk_ft_channel,
                                               DROP CONSTRAINT IF EXISTS fk_ft_error,
                                               DROP CONSTRAINT IF EXISTS pk_fact_transaction;
ALTER TABLE IF EXISTS dwh.fact_customer_daily DROP CONSTRAINT IF EXISTS fk_fcd_customer,
                                               DROP CONSTRAINT IF EXISTS fk_fcd_date,
                                               DROP CONSTRAINT IF EXISTS pk_fact_customer_daily;
ALTER TABLE IF EXISTS dwh.dim_date     DROP CONSTRAINT IF EXISTS pk_dim_date;
ALTER TABLE IF EXISTS dwh.dim_time     DROP CONSTRAINT IF EXISTS pk_dim_time;
ALTER TABLE IF EXISTS dwh.dim_channel  DROP CONSTRAINT IF EXISTS pk_dim_channel;
ALTER TABLE IF EXISTS dwh.dim_error    DROP CONSTRAINT IF EXISTS pk_dim_error;
ALTER TABLE IF EXISTS dwh.dim_location DROP CONSTRAINT IF EXISTS pk_dim_location;
ALTER TABLE IF EXISTS dwh.dim_merchant DROP CONSTRAINT IF EXISTS pk_dim_merchant;
ALTER TABLE IF EXISTS dwh.dim_customer DROP CONSTRAINT IF EXISTS pk_dim_customer;
ALTER TABLE IF EXISTS dwh.dim_card     DROP CONSTRAINT IF EXISTS pk_dim_card;

DROP INDEX IF EXISTS dwh.ix_ft_date, dwh.ix_ft_time, dwh.ix_ft_customer, dwh.ix_ft_merchant,
                     dwh.ix_ft_location, dwh.ix_ft_channel, dwh.ix_ft_date_channel,
                     dwh.ix_dim_customer_nk, dwh.ix_dim_card_nk, dwh.ix_dim_merchant_nk,
                     dwh.ix_dim_date_year, dwh.ix_dim_time_band;
