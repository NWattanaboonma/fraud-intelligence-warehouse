"""
ITCS544 Fraud Intelligence Warehouse - Step 0: Raw Data Audit
=============================================================
Profiles the raw IBM TabFormer files BEFORE any cleaning, so we have the
"before" data-quality numbers for the Progress Report and can pick the
year window (target 5-10M rows).

Input  (put in data/raw/):
    credit_card_transactions-ibm_v2.csv   (~24M rows)
    sd254_users.csv                        (2,000 rows, no ID column -> row index = user id)
    sd254_cards.csv                        (~6,146 rows)

Output (written to reports/audit/):
    audit_report.md        human-readable summary (paste into report)
    *.csv                  detail tables (year counts, nulls, errors, ...)

Run:
    spark-submit src/audit/data_audit.py                 # auto-detect files in data/raw
    python src/audit/data_audit.py --raw data/raw --out reports/audit
"""
import argparse
import glob
import os
import re
import time

from pyspark.sql import SparkSession, DataFrame, Window
from pyspark.sql import functions as F

TARGET_MIN, TARGET_MAX = 5_000_000, 10_000_000


# ----------------------------------------------------------------- helpers
def snake(name: str) -> str:
    """'Is Fraud?' -> 'is_fraud', 'Per Capita Income - Zipcode' -> 'per_capita_income_zipcode'"""
    return re.sub(r"[^0-9a-z]+", "_", name.strip().lower()).strip("_")


def read_raw(spark, path) -> DataFrame:
    # Everything as STRING: we audit the raw text, not Spark's guesses.
    df = spark.read.csv(path, header=True, inferSchema=False)
    return df.toDF(*[snake(c) for c in df.columns])


def with_row_index(df: DataFrame, col_name: str) -> DataFrame:
    """Stable 0-based row index (file order). Needed because users.csv has no ID."""
    rdd = df.rdd.zipWithIndex().map(lambda r: tuple(r[0]) + (r[1],))
    return rdd.toDF(df.columns + [col_name])


def find(raw_dir, pattern, exclude="transaction"):
    hits = sorted(h for h in glob.glob(os.path.join(raw_dir, pattern))
                  if exclude is None or exclude not in os.path.basename(h).lower())
    if not hits:
        raise FileNotFoundError(f"No file matching {pattern} in {raw_dir}")
    return hits[0]


def null_profile(df: DataFrame, table: str) -> list:
    """Per column: NULL, empty/blank string, distinct count."""
    total = df.count()
    exprs = []
    for c in df.columns:
        exprs += [
            F.sum(F.col(c).isNull().cast("int")).alias(f"{c}__null"),
            F.sum((F.trim(F.col(c)) == "").cast("int")).alias(f"{c}__blank"),
            F.approx_count_distinct(c).alias(f"{c}__distinct"),
        ]
    r = df.agg(*exprs).collect()[0].asDict()
    rows = []
    for c in df.columns:
        n, b = r[f"{c}__null"] or 0, r[f"{c}__blank"] or 0
        rows.append((table, c, total, n, b, round(100 * (n + b) / max(total, 1), 3),
                     r[f"{c}__distinct"]))
    return rows


def md_table(headers, rows) -> str:
    out = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    for r in rows:
        out.append("| " + " | ".join(f"{v:,}" if isinstance(v, int) else str(v) for v in r) + " |")
    return "\n".join(out)


# ----------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", default="data/raw")
    ap.add_argument("--out", default="reports/audit")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    t0 = time.time()

    spark = (SparkSession.builder.appName("tabformer-audit")
             .config("spark.sql.shuffle.partitions", "64")
             .config("spark.driver.memory", os.getenv("SPARK_DRIVER_MEMORY", "6g"))
             .getOrCreate())
    spark.sparkContext.setLogLevel("WARN")

    # Several files match "*transaction*" (e.g. the small User0 sample) -> take the LARGEST one.
    tx_path = max(glob.glob(os.path.join(args.raw, "*transaction*.csv")), key=os.path.getsize)
    print(f"Transactions file: {tx_path}")
    tx = read_raw(spark, tx_path).cache()
    users = with_row_index(read_raw(spark, find(args.raw, "*users*.csv")), "user_id").cache()
    cards = read_raw(spark, find(args.raw, "*cards*.csv")).cache()

    rep = ["# Raw Data Audit - IBM TabFormer", "",
           f"_Generated {time.strftime('%Y-%m-%d %H:%M')}_", ""]

    # ---------------------------------------------------- 1. volume
    n_tx, n_users, n_cards = tx.count(), users.count(), cards.count()
    rep += ["## 1. Volume", md_table(["File", "Rows", "Columns"], [
        ("transactions", n_tx, len(tx.columns)),
        ("users", n_users, len(users.columns) - 1),
        ("cards", n_cards, len(cards.columns))]), ""]

    # ---------------------------------------------------- 2. nulls / blanks
    prof = null_profile(tx, "transactions") + null_profile(users.drop("user_id"), "users") \
        + null_profile(cards, "cards")
    spark.createDataFrame(prof, ["table", "column", "rows", "nulls", "blanks", "pct_missing",
                                 "approx_distinct"]) \
        .toPandas().to_csv(f"{args.out}/missing_profile.csv", index=False)
    rep += ["## 2. Missing values (NULL or blank)",
            md_table(["Table", "Column", "Missing", "% missing", "~Distinct"],
                     [(t, c, n + b, p, d) for t, c, _, n, b, p, d in prof if n + b > 0]
                     or [("-", "no missing values", 0, 0, "-")]), ""]

    # ---------------------------------------------------- 3. format / validity (transactions)
    amt_num = F.regexp_replace("amount", r"[$,]", "").cast("double")
    time_ok = F.col("time").rlike(r"^\d{1,2}:\d{2}$")
    ts = F.to_timestamp(F.concat_ws(" ",
                                    F.concat_ws("-", "year", F.lpad("month", 2, "0"), F.lpad("day", 2, "0")),
                                    F.lpad("time", 5, "0")), "yyyy-MM-dd HH:mm")
    checks = tx.agg(
        F.sum(F.col("amount").startswith("$").cast("int")).alias("amount_has_dollar_sign"),
        F.sum(amt_num.isNull().cast("int")).alias("amount_unparseable"),
        F.sum((amt_num < 0).cast("int")).alias("amount_negative_refund"),
        F.sum((amt_num == 0).cast("int")).alias("amount_zero"),
        F.sum((~time_ok).cast("int")).alias("time_bad_format"),
        F.sum(ts.isNull().cast("int")).alias("timestamp_unparseable"),
        F.sum(F.col("errors").isNotNull().cast("int")).alias("rows_with_errors_field"),
        F.sum((~F.col("zip").rlike(r"^\d+(\.0)?$")).cast("int")).alias("zip_non_numeric_or_float"),
        F.sum(F.col("zip").endswith(".0").cast("int")).alias("zip_stored_as_float"),
        F.sum((~F.col("is_fraud").isin("Yes", "No")).cast("int")).alias("label_not_yes_no"),
    ).collect()[0].asDict()
    rep += ["## 3. Format / validity issues (transactions)",
            md_table(["Check", "Rows", "% of rows"],
                     [(k, v or 0, round(100 * (v or 0) / n_tx, 3)) for k, v in checks.items()]), ""]

    # ---------------------------------------------------- 4. duplicates
    dup_full = n_tx - tx.dropDuplicates().count()
    key = ["user", "card", "year", "month", "day", "time", "amount", "merchant_name"]
    dup_key = n_tx - tx.dropDuplicates(key).count()
    rep += ["## 4. Duplicates", md_table(["Type", "Rows"], [
        ("Exact duplicate rows", dup_full),
        ("Same user+card+datetime+amount+merchant", dup_key)]), ""]

    # ---------------------------------------------------- 5. label
    lab = tx.groupBy("is_fraud").count().orderBy("is_fraud").collect()
    rep += ["## 5. Label distribution",
            md_table(["is_fraud", "Rows", "%"], [(r["is_fraud"], r["count"],
                                                  round(100 * r["count"] / n_tx, 4)) for r in lab]), ""]

    # ---------------------------------------------------- 6. rows per year -> window choice
    yr = (tx.groupBy(F.col("year").cast("int").alias("year"))
          .agg(F.count("*").alias("rows"),
               F.sum((F.col("is_fraud") == "Yes").cast("int")).alias("fraud"))
          .orderBy(F.desc("year")).toPandas())
    yr["fraud_pct"] = (100 * yr["fraud"] / yr["rows"]).round(4)
    yr["cum_rows_from_latest"] = yr["rows"].cumsum()
    yr["cum_fraud_from_latest"] = yr["fraud"].cumsum()
    yr.to_csv(f"{args.out}/rows_per_year.csv", index=False)
    in_range = yr[(yr.cum_rows_from_latest >= TARGET_MIN) & (yr.cum_rows_from_latest <= TARGET_MAX)]
    rec = (f"Recommended window: **{int(in_range.year.min())}-{int(yr.year.max())}** "
           f"(largest window within 5-10M) = {int(in_range.cum_rows_from_latest.max()):,} rows, "
           f"{int(in_range.cum_fraud_from_latest.max()):,} fraud") if len(in_range) else \
        "No year window lands exactly in 5-10M; see table and choose manually."
    rep += ["## 6. Rows per year (latest first) - choose the 5-10M window",
            md_table(["Year", "Rows", "Fraud", "Fraud %", "Cum. rows", "Cum. fraud"],
                     [(str(int(r.year)), int(r.rows), int(r.fraud), r.fraud_pct,
                       int(r.cum_rows_from_latest), int(r.cum_fraud_from_latest))
                      for r in yr.itertuples()]), "", rec, ""]

    # ---------------------------------------------------- 7. categorical profiles
    for col, title in [("use_chip", "Channel (Use Chip)"), ("errors", "Errors? values"),
                       ("merchant_state", "Merchant State (top 15)")]:
        d = (tx.groupBy(col).agg(F.count("*").alias("rows"),
                                 F.sum((F.col("is_fraud") == "Yes").cast("int")).alias("fraud"))
             .orderBy(F.desc("rows")).limit(15).collect())
        rep += [f"## 7. {title}", md_table([col, "Rows", "Fraud", "Fraud %"],
                                           [(r[col], r["rows"], r["fraud"],
                                             round(100 * r["fraud"] / r["rows"], 3)) for r in d]), ""]
    # Online rows: is missing state/zip explained by channel?
    miss = (tx.withColumn("state_missing", F.col("merchant_state").isNull())
            .groupBy("use_chip", "state_missing").count().orderBy("use_chip", "state_missing").collect())
    rep += ["### Missing merchant_state by channel (is missing = online?)",
            md_table(["use_chip", "state_missing", "Rows"],
                     [(r["use_chip"], r["state_missing"], r["count"]) for r in miss]), ""]

    # ---------------------------------------------------- 8. referential integrity
    orphan_user = tx.select("user").distinct().join(
        users.select(F.col("user_id").cast("string").alias("user")), "user", "left_anti").count()
    orphan_card = tx.select("user", "card").distinct().join(
        cards.select("user", F.col("card_index").alias("card")), ["user", "card"], "left_anti").count()
    unused_cards = cards.select("user", F.col("card_index").alias("card")).join(
        tx.select("user", "card").distinct(), ["user", "card"], "left_anti").count()
    rep += ["## 8. Referential integrity (for ETL joins)", md_table(["Check", "Count"], [
        ("Distinct users in tx not found in users.csv (row index)", orphan_user),
        ("Distinct (user, card) in tx not found in cards.csv", orphan_card),
        ("Cards with no transactions", unused_cards),
        ("Distinct users in transactions", tx.select("user").distinct().count()),
        ("Distinct merchants", tx.select("merchant_name").distinct().count()),
        ("Distinct MCC codes (need reference lookup)", tx.select("mcc").distinct().count())]), ""]

    # ---------------------------------------------------- 9. users/cards format + SCD evidence
    u = users.agg(
        F.sum(F.col("yearly_income_person").startswith("$").cast("int")).alias("income_has_dollar"),
        F.sum(F.col("total_debt").startswith("$").cast("int")).alias("debt_has_dollar"),
        F.sum(F.col("apartment").isNull().cast("int")).alias("apartment_null"),
    ).collect()[0].asDict()
    c = cards.agg(
        F.sum(F.col("credit_limit").startswith("$").cast("int")).alias("credit_limit_has_dollar"),
        F.sum(F.col("expires").rlike(r"^\d{2}/\d{4}$").cast("int")).alias("expires_MM_YYYY"),
        F.sum(F.col("card_on_dark_web").isin("Yes").cast("int")).alias("card_on_dark_web_yes"),
        F.count(F.col("card_number")).alias("card_number_present_PII"),
        F.count(F.col("cvv")).alias("cvv_present_PII"),
    ).collect()[0].asDict()
    pin = (cards.select((F.col("year_pin_last_changed").cast("int") >
                         F.substring("acct_open_date", -4, 4).cast("int")).alias("pin_changed_after_open"))
           .groupBy("pin_changed_after_open").count().collect())
    rep += ["## 9. users / cards format, PII and SCD evidence",
            md_table(["Check", "Count"], list(u.items()) + list(c.items())
                     + [(f"pin_changed_after_open={r[0]}", r[1]) for r in pin]),
            "", "> card_number and cvv are PII -> drop or SHA-256 hash in staging.", ""]

    # activity span per customer -> supports SCD Type 2 yearly snapshots
    span = (tx.groupBy("user").agg(F.min(F.col("year").cast("int")).alias("y0"),
                                   F.max(F.col("year").cast("int")).alias("y1"),
                                   F.count("*").alias("n"))
            .agg(F.expr("percentile_approx(y1 - y0 + 1, 0.5)").alias("median_active_years"),
                 F.expr("percentile_approx(n, 0.5)").alias("median_tx_per_user"),
                 F.min("n").alias("min_tx_per_user")).collect()[0].asDict())
    rep += ["### Customer history depth (does SCD Type 2 have something to track?)",
            md_table(["Metric", "Value"], list(span.items())), ""]

    rep += [f"_Runtime: {time.time() - t0:,.0f}s_"]
    with open(f"{args.out}/audit_report.md", "w", encoding="utf-8") as f:
        f.write("\n".join(rep))
    print("\n".join(rep))
    print(f"\nSaved -> {args.out}/audit_report.md")
    spark.stop()


if __name__ == "__main__":
    main()
