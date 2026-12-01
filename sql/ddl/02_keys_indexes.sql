-- Configuration B: primary keys, foreign keys (the star schema's referential integrity)
-- and B-tree indexes on the fact table's foreign-key columns.

-- Primary keys = surrogate keys of each dimension
ALTER TABLE dwh.dim_date     ADD CONSTRAINT pk_dim_date     PRIMARY KEY (date_key);
ALTER TABLE dwh.dim_time     ADD CONSTRAINT pk_dim_time     PRIMARY KEY (time_key);
ALTER TABLE dwh.dim_channel  ADD CONSTRAINT pk_dim_channel  PRIMARY KEY (channel_key);
ALTER TABLE dwh.dim_error    ADD CONSTRAINT pk_dim_error    PRIMARY KEY (error_key);
ALTER TABLE dwh.dim_location ADD CONSTRAINT pk_dim_location PRIMARY KEY (location_sk);
ALTER TABLE dwh.dim_merchant ADD CONSTRAINT pk_dim_merchant PRIMARY KEY (merchant_sk);
ALTER TABLE dwh.dim_customer ADD CONSTRAINT pk_dim_customer PRIMARY KEY (customer_sk);
ALTER TABLE dwh.dim_card     ADD CONSTRAINT pk_dim_card     PRIMARY KEY (card_sk);

-- Fact primary keys: degenerate dimension / snapshot grain
ALTER TABLE dwh.fact_transaction    ADD CONSTRAINT pk_fact_transaction    PRIMARY KEY (transaction_id);
ALTER TABLE dwh.fact_customer_daily ADD CONSTRAINT pk_fact_customer_daily PRIMARY KEY (customer_sk, date_key);

-- Foreign keys: every fact row must point at an existing dimension row
ALTER TABLE dwh.fact_transaction
  ADD CONSTRAINT fk_ft_date     FOREIGN KEY (date_key)    REFERENCES dwh.dim_date,
  ADD CONSTRAINT fk_ft_time     FOREIGN KEY (time_key)    REFERENCES dwh.dim_time,
  ADD CONSTRAINT fk_ft_customer FOREIGN KEY (customer_sk) REFERENCES dwh.dim_customer,
  ADD CONSTRAINT fk_ft_card     FOREIGN KEY (card_sk)     REFERENCES dwh.dim_card,
  ADD CONSTRAINT fk_ft_merchant FOREIGN KEY (merchant_sk) REFERENCES dwh.dim_merchant,
  ADD CONSTRAINT fk_ft_location FOREIGN KEY (location_sk) REFERENCES dwh.dim_location,
  ADD CONSTRAINT fk_ft_channel  FOREIGN KEY (channel_key) REFERENCES dwh.dim_channel,
  ADD CONSTRAINT fk_ft_error    FOREIGN KEY (error_key)   REFERENCES dwh.dim_error;
ALTER TABLE dwh.fact_customer_daily
  ADD CONSTRAINT fk_fcd_customer FOREIGN KEY (customer_sk) REFERENCES dwh.dim_customer,
  ADD CONSTRAINT fk_fcd_date     FOREIGN KEY (date_key)    REFERENCES dwh.dim_date;

-- Indexes on fact foreign keys (PostgreSQL does not create these automatically)
CREATE INDEX ix_ft_date         ON dwh.fact_transaction (date_key);
CREATE INDEX ix_ft_time         ON dwh.fact_transaction (time_key);
CREATE INDEX ix_ft_customer     ON dwh.fact_transaction (customer_sk);
CREATE INDEX ix_ft_merchant     ON dwh.fact_transaction (merchant_sk);
CREATE INDEX ix_ft_location     ON dwh.fact_transaction (location_sk);
CREATE INDEX ix_ft_channel      ON dwh.fact_transaction (channel_key);
CREATE INDEX ix_ft_date_channel ON dwh.fact_transaction (date_key, channel_key) INCLUDE (is_fraud, amount);

-- Natural-key lookups on dimensions (used by ETL and by SCD2 point-in-time queries)
CREATE INDEX ix_dim_customer_nk ON dwh.dim_customer (user_id, effective_from, effective_to);
CREATE INDEX ix_dim_card_nk     ON dwh.dim_card (user_id, card_index, effective_from, effective_to);
CREATE INDEX ix_dim_merchant_nk ON dwh.dim_merchant (merchant_id, mcc);
CREATE INDEX ix_dim_date_year   ON dwh.dim_date (year);
CREATE INDEX ix_dim_time_band   ON dwh.dim_time (time_band);

ANALYZE;
