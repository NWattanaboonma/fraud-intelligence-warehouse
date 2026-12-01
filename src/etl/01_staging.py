"""
ITCS544 Fraud Intelligence Warehouse - Step 1: Staging
======================================================
raw CSV  ->  cleaned, typed, deduplicated, PII-protected tables

Every fix below comes from a finding in reports/audit/audit_report.md.

Outputs
    PostgreSQL  staging.stg_transactions, staging.stg_users, staging.stg_cards
                staging.etl_log  (rows in / out / rejected per step)
    Parquet     data/staging/*   (fast re-reads for the DWH step; small file for Part B)
    Reports     reports/staging/staging_report.md  ("after cleaning" numbers + checks)

Run (inside Docker):
    spark-submit --packages org.postgresql:postgresql:42.7.4 src/etl/01_staging.py
Test without Postgres:
    python src/etl/01_staging.py --skip-db
"""
import argparse
import datetime as dt
import glob
import os
import re
import time
import uuid

from pyspark.sql import SparkSession, DataFrame, Window
from pyspark.sql import functions as F
from pyspark.sql import types as T

# ---------------------------------------------------------------- decisions (from the audit)
YEAR_FROM, YEAR_TO = 2015, 2019   # fact window: 8.58M rows; 2020 dropped (0 fraud labels, partial year)
HISTORY_YEAR = 2014               # loaded only as look-back history for behavior features
US_STATES = set("""AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV
NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC""".split())
ERROR_TYPES = ["Bad PIN", "Insufficient Balance", "Technical Glitch", "Bad Card Number",
               "Bad CVV", "Bad Expiration", "Bad Zipcode"]
MONEY = r"[$,]"


# ---------------------------------------------------------------- helpers
def snake(name):
    return re.sub(r"[^0-9a-z]+", "_", name.strip().lower()).strip("_")


def read_raw(spark, path):
    df = spark.read.csv(path, header=True, inferSchema=False)
    return df.toDF(*[snake(c) for c in df.columns])


def money(col):
    return F.regexp_replace(F.col(col), MONEY, "").cast(T.DecimalType(14, 2))


def sha256(col):
    return F.sha2(F.col(col).cast("string"), 256)


class EtlLog:
    """Collects one row per step -> staging.etl_log + reports/staging/etl_log.csv"""

    def __init__(self, run_id):
        self.run_id, self.rows = run_id, []

    def add(self, step, rows_in, rows_out, note="", started=None):
        now = dt.datetime.now()
        self.rows.append((self.run_id, step, int(rows_in), int(rows_out),
                          int(rows_in - rows_out), note, started or now, now))
        print(f"  [{step}] in={rows_in:,} out={rows_out:,} rejected={rows_in - rows_out:,}  {note}")


def md_table(headers, rows):
    out = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    for r in rows:
        out.append("| " + " | ".join(f"{v:,}" if isinstance(v, int) else str(v) for v in r) + " |")
    return "\n".join(out)


# ---------------------------------------------------------------- transactions
def clean_transactions(tx: DataFrame, log: EtlLog):
    t0 = dt.datetime.now()
    n_raw = tx.count()

    # 1) year window (+ one history year)
    tx = tx.withColumn("year", F.col("year").cast("int")) \
           .filter(F.col("year").between(HISTORY_YEAR, YEAR_TO))
    n_window = tx.count()
    log.add("tx_filter_years", n_raw, n_window,
            f"keep {HISTORY_YEAR}-{YEAR_TO}; drop <{HISTORY_YEAR} and 2020 (no fraud labels)", t0)

    # 2) exact duplicates (audit: 66 rows over all years)
    t0 = dt.datetime.now()
    tx = tx.dropDuplicates()
    n_dedup = tx.count()
    log.add("tx_drop_exact_duplicates", n_window, n_dedup, "identical in all 15 columns", t0)

    # 3) typing and standardisation
    t0 = dt.datetime.now()
    state = F.upper(F.trim(F.col("merchant_state")))
    zip_clean = F.lpad(F.regexp_replace(F.col("zip"), r"\.0$", ""), 5, "0")
    online = F.col("use_chip") == "Online Transaction"
    errors = F.coalesce(F.col("errors"), F.lit(""))

    tx = (tx
          .withColumn("user_id", F.col("user").cast("int"))
          .withColumn("card_index", F.col("card").cast("int"))
          .withColumn("month", F.col("month").cast("int"))
          .withColumn("day", F.col("day").cast("int"))
          .withColumn("txn_ts", F.to_timestamp(F.format_string(
              "%04d-%02d-%02d %s", F.col("year"), F.col("month"), F.col("day"),
              F.lpad(F.col("time"), 5, "0")), "yyyy-MM-dd HH:mm"))
          .withColumn("amount", money("amount"))
          .withColumn("is_refund", (F.col("amount") < 0).cast("int"))
          .withColumn("is_zero_amount", (F.col("amount") == 0).cast("int"))
          .withColumn("channel", F.regexp_replace(F.col("use_chip"), " Transaction$", ""))
          .withColumn("merchant_id", F.col("merchant_name").cast("long"))   # merchant "name" is an ID
          .withColumn("merchant_city", F.trim(F.col("merchant_city")))
          # missing-state rule (audit sec. 7 + staging check 3):
          #   online channel OR merchant_city "ONLINE" -> ONLINE, otherwise UNKNOWN
          .withColumn("merchant_state_clean",
                      F.when(state.isNotNull(), state)
                       .when(online | (F.upper(F.col("merchant_city")) == "ONLINE"), F.lit("ONLINE"))
                       .otherwise(F.lit("UNKNOWN")))
          # conflict: channel says Chip/Swipe but the merchant is ONLINE (7,347 rows in 2015-19)
          .withColumn("is_channel_conflict",
                      ((~online) & (F.upper(F.col("merchant_city")) == "ONLINE")).cast("int"))
          .withColumn("is_foreign",
                      (state.isNotNull() & ~state.isin(*US_STATES)).cast("int"))
          .withColumn("merchant_zip",
                      F.when(F.col("zip").isNotNull(), zip_clean))
          .withColumn("mcc", F.col("mcc").cast("int"))
          # junk-dimension flags: split the multi-valued Errors? field
          .withColumn("has_error", (F.length(errors) > 0).cast("int")))
    for e in ERROR_TYPES:
        tx = tx.withColumn("err_" + snake(e), errors.contains(e).cast("int"))
    tx = tx.withColumn("is_fraud", (F.col("is_fraud") == "Yes").cast("int"))

    # 4) near-duplicates: same key but not identical -> keep, flag for review
    key = ["user_id", "card_index", "txn_ts", "amount", "merchant_id"]
    tx = tx.withColumn("is_possible_dup",
                       (F.count("*").over(Window.partitionBy(*key)) > 1).cast("int"))

    # 5) reject rows that still cannot be typed (expected 0 - audit found none)
    bad = F.col("txn_ts").isNull() | F.col("amount").isNull() | F.col("user_id").isNull()
    tx = tx.filter(~bad)
    tx = tx.withColumn("is_history", (F.col("year") < YEAR_FROM).cast("int"))

    keep = (["user_id", "card_index", "txn_ts", "year", "month", "day", "amount", "is_refund",
             "is_zero_amount", "channel", "merchant_id", "merchant_city", "merchant_state_clean",
             "merchant_zip", "is_foreign", "is_channel_conflict", "mcc", "has_error"]
            + ["err_" + snake(e) for e in ERROR_TYPES]
            + ["is_fraud", "is_possible_dup", "is_history"])
    tx = tx.select(*keep).withColumnRenamed("merchant_state_clean", "merchant_state").cache()
    n_out = tx.count()
    log.add("tx_type_and_standardise", n_dedup, n_out,
            "amount->decimal, timestamp, zip, state fill, error flags, label 0/1", t0)
    return tx


# ---------------------------------------------------------------- users / cards
def clean_users(users: DataFrame, log: EtlLog):
    t0 = dt.datetime.now()
    n = users.count()
    # users.csv has NO id column: row order = user id (0-based)
    users = users.rdd.zipWithIndex().map(lambda r: tuple(r[0]) + (r[1],)) \
                 .toDF(users.columns + ["user_id"])
    out = users.select(
        F.col("user_id").cast("int"),
        sha256("person").alias("person_hash"),                 # PII: name -> hash
        F.col("current_age").cast("int"), F.col("retirement_age").cast("int"),
        F.col("birth_year").cast("int"), F.col("birth_month").cast("int"),
        F.col("gender"),
        F.col("city"), F.col("state"),
        F.lpad(F.col("zipcode"), 5, "0").alias("zipcode"),
        F.col("latitude").cast("double"), F.col("longitude").cast("double"),
        money("per_capita_income_zipcode").alias("per_capita_income_zip"),
        money("yearly_income_person").alias("yearly_income"),
        money("total_debt").alias("total_debt"),
        F.col("fico_score").cast("int"), F.col("num_credit_cards").cast("int"),
    )                                                           # address + apartment dropped (PII)
    log.add("users_clean", n, out.count(), "$ -> decimal, hash name, drop address/apartment", t0)
    return out


def clean_cards(cards: DataFrame, log: EtlLog):
    t0 = dt.datetime.now()
    n = cards.count()
    out = cards.select(
        F.col("user").cast("int").alias("user_id"),
        F.col("card_index").cast("int"),
        F.col("card_brand"), F.col("card_type"),
        sha256("card_number").alias("card_number_hash"),        # PII: hash, CVV dropped entirely
        F.last_day(F.to_date(F.concat(F.lit("01/"), F.col("expires")), "dd/MM/yyyy")).alias("expires_date"),
        (F.upper(F.col("has_chip")) == "YES").cast("int").alias("has_chip"),
        F.col("cards_issued").cast("int"),
        money("credit_limit").alias("credit_limit"),
        F.to_date(F.concat(F.lit("01/"), F.col("acct_open_date")), "dd/MM/yyyy").alias("acct_open_date"),
        F.col("year_pin_last_changed").cast("int"),
    )                                                           # card_on_dark_web dropped (constant "No")
    log.add("cards_clean", n, out.count(), "hash card number, drop CVV + dark_web, dates, $ -> decimal", t0)
    return out


# ---------------------------------------------------------------- after-cleaning checks
def staging_report(tx, users, cards, log, out_dir, runtime):
    fact = tx.filter("is_history = 0")
    s = fact.agg(
        F.count("*").alias("rows"), F.sum("is_fraud").alias("fraud"),
        F.sum(F.col("amount").isNull().cast("int")).alias("amount_null"),
        F.sum(F.col("txn_ts").isNull().cast("int")).alias("ts_null"),
        F.sum(F.col("merchant_state").isNull().cast("int")).alias("state_null"),
        F.sum(F.col("merchant_zip").endswith(".0").cast("int")).alias("zip_still_float"),
        F.sum("is_refund").alias("refunds"), F.sum("is_zero_amount").alias("zero_amount"),
        F.sum("is_foreign").alias("foreign"), F.sum("is_possible_dup").alias("possible_dups"),
        F.sum("is_channel_conflict").alias("channel_conflict_chip_but_online"),
    ).collect()[0].asDict()

    by_state_fill = (fact.filter(F.col("merchant_state").isin("ONLINE", "UNKNOWN"))
                     .groupBy("merchant_state", "channel").count().orderBy("merchant_state").collect())
    foreign = (fact.filter("is_foreign = 1").groupBy("merchant_state")
               .agg(F.count("*").alias("rows"), F.sum("is_fraud").alias("fraud"),
                    F.sum(F.col("merchant_zip").isNull().cast("int")).alias("zip_missing"))
               .orderBy(F.desc("rows")).limit(20).collect())
    unknown = (fact.filter("merchant_state = 'UNKNOWN'")
               .groupBy("merchant_city").count().orderBy(F.desc("count")).limit(10).collect())
    dups = (fact.filter("is_possible_dup = 1")
            .agg(F.count("*").alias("rows"), F.sum("has_error").alias("with_error"),
                 F.sum("is_fraud").alias("fraud")).collect()[0].asDict())
    channel = (fact.groupBy("channel").agg(F.count("*").alias("rows"), F.sum("is_fraud").alias("fraud"))
               .orderBy("channel").collect())

    rep = ["# Staging Report (after cleaning)", "", f"_Generated {time.strftime('%Y-%m-%d %H:%M')}_", "",
           "## ETL log", md_table(["Step", "Rows in", "Rows out", "Rejected", "Note"],
                                  [(r[1], r[2], r[3], r[4], r[5]) for r in log.rows]), "",
           f"## After-cleaning quality (fact window {YEAR_FROM}-{YEAR_TO}, history year excluded)",
           md_table(["Check", "Value"], list(s.items())), "",
           "## Check 1 - how missing merchant_state was filled",
           md_table(["Filled as", "Channel", "Rows"], [(r[0], r[1], r[2]) for r in by_state_fill]), "",
           "## Check 2 - non-US merchant_state values (hypothesis: foreign merchants)",
           md_table(["merchant_state", "Rows", "Fraud", "Zip missing"],
                    [(r[0], r[1], r[2], r[3]) for r in foreign]) if foreign else "_none_", "",
           "## Check 3 - rows still UNKNOWN after the ONLINE-city rule (expected 0)",
           md_table(["merchant_city", "Rows"], [(r[0], r[1]) for r in unknown]) if unknown else "_none_", "",
           "## Check 4 - near-duplicates kept and flagged",
           md_table(["Metric", "Value"], list(dups.items())), "",
           "## Fraud by channel (after cleaning)",
           md_table(["Channel", "Rows", "Fraud", "Fraud %"],
                    [(r[0], r[1], r[2], round(100 * r[2] / r[1], 3)) for r in channel]), "",
           f"_Runtime: {runtime:,.0f}s_"]
    path = os.path.join(out_dir, "staging_report.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(rep))
    print("\n".join(rep))
    print(f"\nSaved -> {path}")


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", default="data/raw")
    ap.add_argument("--parquet", default="data/staging")
    ap.add_argument("--report", default="reports/staging")
    ap.add_argument("--skip-db", action="store_true", help="do not write to PostgreSQL")
    args = ap.parse_args()
    os.makedirs(args.report, exist_ok=True)
    start = time.time()

    builder = SparkSession.builder.appName("tabformer-staging")
    if not args.skip_db:   # JDBC driver only needed when writing to PostgreSQL
        builder = builder.config("spark.jars.packages", "org.postgresql:postgresql:42.7.4")
    spark = (builder
             .config("spark.sql.shuffle.partitions", "64")
             .config("spark.sql.session.timeZone", "UTC")
             .config("spark.driver.memory", os.getenv("SPARK_DRIVER_MEMORY", "6g"))
             .getOrCreate())
    spark.sparkContext.setLogLevel("WARN")
    log = EtlLog(time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6])
    print(f"ETL run {log.run_id}")

    tx_path = max(glob.glob(os.path.join(args.raw, "*transaction*.csv")), key=os.path.getsize)
    users_path = glob.glob(os.path.join(args.raw, "*users*.csv"))[0]
    cards_path = glob.glob(os.path.join(args.raw, "*cards*.csv"))[0]

    tx = clean_transactions(read_raw(spark, tx_path), log)
    users = clean_users(read_raw(spark, users_path), log)
    cards = clean_cards(read_raw(spark, cards_path), log)

    # integrity after cleaning: every transaction must match a user and a card
    t0 = dt.datetime.now()
    n = tx.count()
    tx = tx.join(users.select("user_id"), "user_id", "left_semi") \
           .join(cards.select("user_id", "card_index"), ["user_id", "card_index"], "left_semi").cache()
    log.add("tx_referential_integrity", n, tx.count(), "drop tx without matching user/card", t0)

    # ---- write parquet
    tx.write.mode("overwrite").partitionBy("year").parquet(f"{args.parquet}/transactions")
    users.write.mode("overwrite").parquet(f"{args.parquet}/users")
    cards.write.mode("overwrite").parquet(f"{args.parquet}/cards")

    # ---- write PostgreSQL
    if not args.skip_db:
        url = os.getenv("PG_URL", "jdbc:postgresql://postgres:5432/fraud_dwh")
        props = {"user": os.getenv("PG_USER", "dwh"), "password": os.getenv("PG_PASSWORD", "dwh"),
                 "driver": "org.postgresql.Driver", "batchsize": "20000", "reWriteBatchedInserts": "true"}
        for name, df in [("stg_users", users), ("stg_cards", cards), ("stg_transactions", tx)]:
            t0 = time.time()
            df.repartition(8).write.jdbc(url, f"staging.{name}", mode="overwrite", properties=props)
            print(f"  wrote staging.{name} in {time.time() - t0:,.0f}s")
        log_df = spark.createDataFrame(log.rows, "run_id string, step string, rows_in long, rows_out long, "
                                                 "rows_rejected long, note string, started_at timestamp, "
                                                 "finished_at timestamp")
        log_df.write.jdbc(url, "staging.etl_log", mode="append", properties=props)

    import csv
    with open(os.path.join(args.report, "etl_log.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["run_id", "step", "rows_in", "rows_out", "rows_rejected", "note", "started_at", "finished_at"])
        w.writerows(log.rows)

    staging_report(tx, users, cards, log, args.report, time.time() - start)
    spark.stop()


if __name__ == "__main__":
    main()
