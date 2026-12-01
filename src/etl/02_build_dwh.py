"""
ITCS544 Fraud Intelligence Warehouse - Step 2: Build the star schema (Kimball)
============================================================================
staging (parquet)  +  reference data  ->  dimensions + facts in PostgreSQL schema `dwh`

Dimensions
    dim_date        1 row per calendar day (holidays from reference data)
    dim_time        1 row per minute of the day (1,440 rows)
    dim_channel     Swipe / Chip / Online
    dim_error       JUNK dimension: every combination of the 7 error flags
    dim_location    merchant city/state/zip -> country, Census region, lat/long
    dim_merchant    merchant + MCC category                        SCD TYPE 3 (activity level)
    dim_customer    customer profile                               SCD TYPE 2 (age band, spend tier)
    dim_card        card profile                                   SCD TYPE 2 (PIN change)
Facts
    fact_transaction      grain: one card transaction; transaction_id = DEGENERATE dimension
                          + behavior features computed from the customer's own history
    fact_customer_daily   grain: one customer per day (periodic snapshot)

Run (inside Docker):
    spark-submit --packages org.postgresql:postgresql:42.7.4 src/etl/02_build_dwh.py
Test without Postgres:
    python src/etl/02_build_dwh.py --skip-db
"""
import argparse
import os
import time

from pyspark.sql import SparkSession, DataFrame, Window
from pyspark.sql import functions as F

FACT_FROM, FACT_TO = "2015-01-01", "2019-12-31"
DIM_FROM = "2014-01-01"
END_OF_TIME = "9999-12-31"
ERR = ["err_bad_pin", "err_insufficient_balance", "err_technical_glitch", "err_bad_card_number",
       "err_bad_cvv", "err_bad_expiration", "err_bad_zipcode"]


def md_table(headers, rows):
    out = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    for r in rows:
        out.append("| " + " | ".join(f"{v:,}" if isinstance(v, int) else str(v) for v in r) + " |")
    return "\n".join(out)


def surrogate(df: DataFrame, name: str, order_cols) -> DataFrame:
    """Surrogate key 1..N (small dimensions only: single-partition window)."""
    return df.withColumn(name, F.row_number().over(Window.orderBy(*order_cols)))


# =============================================================== simple dimensions
def build_dim_date(spark, holidays: DataFrame):
    d = spark.sql(f"SELECT explode(sequence(to_date('{DIM_FROM}'), to_date('{FACT_TO}'))) AS full_date")
    return (d.join(holidays.select(F.to_date("date").alias("full_date"), "holiday_name"), "full_date", "left")
            .select(F.date_format("full_date", "yyyyMMdd").cast("int").alias("date_key"),
                    "full_date",
                    F.dayofmonth("full_date").alias("day"),
                    F.month("full_date").alias("month"),
                    F.date_format("full_date", "MMMM").alias("month_name"),
                    F.quarter("full_date").alias("quarter"),
                    F.year("full_date").alias("year"),
                    F.date_format("full_date", "EEEE").alias("day_name"),
                    F.dayofweek("full_date").alias("day_of_week"),            # 1 = Sunday
                    F.dayofweek("full_date").isin(1, 7).cast("int").alias("is_weekend"),
                    F.col("holiday_name").isNotNull().cast("int").alias("is_holiday"),
                    "holiday_name"))


def build_dim_time(spark):
    t = spark.range(0, 1440).withColumnRenamed("id", "m")
    hour = (F.col("m") / 60).cast("int")
    return t.select(
        (hour * 100 + F.col("m") % 60).cast("int").alias("time_key"),        # HHMM, e.g. 1435
        hour.alias("hour"), (F.col("m") % 60).cast("int").alias("minute"),
        F.when(hour < 6, "Night (00-05)").when(hour < 12, "Morning (06-11)")
         .when(hour < 18, "Afternoon (12-17)").otherwise("Evening (18-23)").alias("time_band"))


def build_dim_channel(tx):
    ch = tx.select("channel").distinct()
    return surrogate(ch, "channel_key", ["channel"]).select(
        "channel_key", F.col("channel").alias("channel_name"),
        (F.col("channel") != "Online").cast("int").alias("is_card_present"))


def build_dim_error(tx):
    combos = tx.select(*ERR).distinct()
    names = [F.when(F.col(c) == 1, F.lit(c.replace("err_", "").replace("_", " ").title())) for c in ERR]
    label = F.concat_ws(", ", *names)
    combos = combos.withColumn("error_label", F.when(label == "", "No Error").otherwise(label)) \
                   .withColumn("error_count", sum(F.col(c) for c in ERR))
    return surrogate(combos, "error_key", ["error_count", "error_label"]) \
        .select("error_key", "error_label", "error_count", *ERR)


# =============================================================== location
def build_dim_location(tx, zip_geo, state_region):
    loc = tx.select("merchant_city", "merchant_state", "merchant_zip").distinct()
    loc = (loc.join(state_region.withColumnRenamed("state", "merchant_state"), "merchant_state", "left")
              .join(zip_geo.select(F.col("zip").alias("merchant_zip"), "latitude", "longitude"),
                    "merchant_zip", "left"))
    kind = (F.when(F.col("merchant_state") == "ONLINE", "Online")
             .when(F.col("merchant_state") == "UNKNOWN", "Unknown")
             .when(F.col("region").isNotNull(), "United States")
             .otherwise("International"))
    loc = (loc.withColumn("location_type", kind)
              .withColumn("country", F.when(kind == "United States", "United States")
                                      .when(kind == "International", F.initcap("merchant_state"))
                                      .otherwise(kind))
              .withColumn("region", F.coalesce("region", kind))
              .withColumn("division", F.coalesce("division", kind)))
    loc = surrogate(loc, "location_sk", ["location_type", "merchant_state", "merchant_city", "merchant_zip"])
    return loc.select("location_sk", F.col("merchant_city").alias("city"),
                      F.col("merchant_state").alias("state_or_country"), F.col("merchant_zip").alias("zip"),
                      "country", "division", "region", "location_type", "latitude", "longitude")


# =============================================================== merchant (SCD 3)
def activity_level(n):
    return (F.when(n.isNull() | (n == 0), "Dormant").when(n < 10, "Low")
             .when(n < 100, "Medium").otherwise("High"))


def build_dim_merchant(tx, mcc):
    """SCD TYPE 3: keep the CURRENT and the PREVIOUS value side by side.
    Attribute = activity level (yearly transaction volume). Current = 2019, previous = 2018.
    Volume only - NOT fraud labels - so the dimension never leaks the target into mining."""
    m = tx.groupBy("merchant_id", "mcc").agg(
        F.sum(F.when(F.col("year") == 2019, 1).otherwise(0)).alias("n_2019"),
        F.sum(F.when(F.col("year") == 2018, 1).otherwise(0)).alias("n_2018"),
        F.min("txn_ts").alias("first_seen_ts"))
    m = (m.join(mcc, "mcc", "left")
          .withColumn("mcc_description", F.coalesce("mcc_description", F.lit("Unknown MCC")))
          .withColumn("mcc_category", F.coalesce("mcc_category", F.lit("Unknown")))
          .withColumn("current_activity_level", activity_level(F.col("n_2019")))
          .withColumn("previous_activity_level", activity_level(F.col("n_2018")))
          .withColumn("activity_level_changed",
                      (F.col("current_activity_level") != F.col("previous_activity_level")).cast("int"))
          .withColumn("activity_effective_year", F.lit(2019)))
    m = m.withColumn("merchant_sk", F.row_number().over(Window.orderBy("merchant_id", "mcc")))
    return m.select("merchant_sk", "merchant_id", "mcc", "mcc_description", "mcc_category",
                    "current_activity_level", "previous_activity_level", "activity_level_changed",
                    "activity_effective_year", F.to_date("first_seen_ts").alias("first_seen_date"))


# =============================================================== customer (SCD 2)
def build_dim_customer(users, tx):
    """SCD TYPE 2: a NEW ROW every time a tracked attribute changes, with effective dates.
    Tracked (change over time):
        age_band   - from birth_year, changes as the customer gets older
        spend_tier - Low/Medium/High from the PREVIOUS year's total spend (known on Jan 1,
                     so no information from the future leaks into that year's transactions)
    Static attributes (Type 1): gender, home location, income, FICO, ..."""
    years = tx.select("year").distinct()
    spend = tx.groupBy("user_id", "year").agg(F.sum("amount").alias("spend"))
    base = users.select("user_id", "birth_year").crossJoin(years)
    prev = spend.withColumnRenamed("spend", "prev_spend").withColumn("year", F.col("year") + 1)
    y = base.join(prev, ["user_id", "year"], "left")
    rank = F.percent_rank().over(Window.partitionBy("year").orderBy(F.coalesce("prev_spend", F.lit(0))))
    first_year = y.agg(F.min("year")).collect()[0][0]
    age = F.col("year") - F.col("birth_year")
    y = (y.withColumn("spend_tier",
                      F.when(F.col("year") == first_year, "New")        # no previous year loaded
                       .when(rank < 1 / 3, "Low").when(rank < 2 / 3, "Medium").otherwise("High"))
          .withColumn("age_band", F.when(age < 30, "18-29").when(age < 45, "30-44")
                                   .when(age < 65, "45-64").otherwise("65+")))
    # collapse consecutive years with the same (age_band, spend_tier) into one version
    w = Window.partitionBy("user_id").orderBy("year")
    y = (y.withColumn("changed", F.coalesce(
            (F.lag("age_band").over(w) != F.col("age_band")) |
            (F.lag("spend_tier").over(w) != F.col("spend_tier")), F.lit(True)).cast("int"))
          .withColumn("version", F.sum("changed").over(w)))
    v = y.groupBy("user_id", "version", "age_band", "spend_tier").agg(
        F.min("year").alias("y0"), F.max("year").alias("y1"))
    last_version = F.max("version").over(Window.partitionBy("user_id"))
    v = (v.withColumn("is_current", (F.col("version") == last_version).cast("int"))
          .withColumn("effective_from", F.when(F.col("version") == 1, F.to_date(F.lit("1900-01-01")))
                                         .otherwise(F.to_date(F.format_string("%d-01-01", "y0"))))
          .withColumn("effective_to", F.when(F.col("is_current") == 1, F.to_date(F.lit(END_OF_TIME)))
                                       .otherwise(F.to_date(F.format_string("%d-12-31", "y1")))))
    income_band = (F.when(F.col("yearly_income") < 30000, "<30k").when(F.col("yearly_income") < 60000, "30-60k")
                    .when(F.col("yearly_income") < 100000, "60-100k").otherwise("100k+"))
    c = v.join(users, "user_id")
    c = c.withColumn("customer_sk", F.row_number().over(Window.orderBy("user_id", "version")))
    return c.select("customer_sk", "user_id", "version", "effective_from", "effective_to", "is_current",
                    "age_band", "spend_tier",
                    "person_hash", "gender", "birth_year", "city", "state", "zipcode", "latitude", "longitude",
                    "yearly_income", income_band.alias("income_band"), "total_debt", "fico_score",
                    "num_credit_cards")


# =============================================================== card (SCD 2)
def build_dim_card(cards):
    """SCD TYPE 2 on PIN status: cards whose PIN was changed after the account opened get
    two versions - 'Original PIN' until the change year, 'PIN Changed' from Jan 1 of that year."""
    pin_year = F.col("year_pin_last_changed")
    changed = pin_year > F.year("acct_open_date")
    v1 = cards.withColumn("version", F.lit(1)) \
        .withColumn("pin_status", F.lit("Original PIN")) \
        .withColumn("effective_from", F.to_date(F.lit("1900-01-01"))) \
        .withColumn("effective_to", F.when(changed, F.to_date(F.format_string("%d-12-31", pin_year - 1)))
                                     .otherwise(F.to_date(F.lit(END_OF_TIME))))
    v2 = cards.filter(changed).withColumn("version", F.lit(2)) \
        .withColumn("pin_status", F.lit("PIN Changed")) \
        .withColumn("effective_from", F.to_date(F.format_string("%d-01-01", pin_year))) \
        .withColumn("effective_to", F.to_date(F.lit(END_OF_TIME)))
    c = v1.unionByName(v2)
    c = c.withColumn("is_current", (F.col("effective_to") == F.to_date(F.lit(END_OF_TIME))).cast("int"))
    c = c.withColumn("card_sk", F.row_number().over(Window.orderBy("user_id", "card_index", "version")))
    return c.select("card_sk", "user_id", "card_index", "version", "effective_from", "effective_to",
                    "is_current", "pin_status", "year_pin_last_changed", "card_brand", "card_type",
                    "card_number_hash", "has_chip", "cards_issued", "credit_limit", "acct_open_date",
                    "expires_date")


# =============================================================== behavior features
def add_behavior_features(tx, users):
    """Features that compare each transaction with the SAME customer's own past.
    Windows only look BACKWARDS (rows before the current one), so no future information is used.
    2014 transactions are included here as history, then removed from the fact table."""
    tx = tx.withColumn("ts_sec", F.col("txn_ts").cast("long"))
    w_user = Window.partitionBy("user_id").orderBy("ts_sec", "merchant_id", "amount")
    w_past = w_user.rowsBetween(Window.unboundedPreceding, -1)
    w_24h = Window.partitionBy("user_id").orderBy("ts_sec").rangeBetween(-86400, -1)
    w_merch = Window.partitionBy("user_id", "merchant_id").orderBy("ts_sec")
    w_city = Window.partitionBy("user_id", "merchant_city", "merchant_state").orderBy("ts_sec")

    mean_past, std_past = F.avg("amount").over(w_past), F.stddev("amount").over(w_past)
    tx = (tx
          .withColumn("prior_txn_count", F.count("amount").over(w_past))
          .withColumn("amount_zscore",
                      F.when((F.col("prior_txn_count") >= 5) & (std_past > 0),
                             F.round((F.col("amount") - mean_past) / std_past, 3)))
          .withColumn("minutes_since_last_txn",
                      ((F.col("ts_sec") - F.lag("ts_sec").over(w_user)) / 60).cast("int"))
          .withColumn("txn_count_24h", F.count("*").over(w_24h))
          .withColumn("is_new_merchant", (F.row_number().over(w_merch) == 1).cast("int"))
          .withColumn("is_new_city", F.when(F.col("merchant_state") == "ONLINE", 0)
                      .otherwise((F.row_number().over(w_city) == 1).cast("int"))))

    # distance from the customer's home (haversine, km) - only when the merchant zip is known
    home = users.select("user_id", F.col("latitude").alias("home_lat"), F.col("longitude").alias("home_lon"))
    tx = tx.join(F.broadcast(home), "user_id", "left")
    return tx


def haversine_km(lat1, lon1, lat2, lon2):
    r = F.lit(6371.0)
    dlat, dlon = F.radians(lat2 - lat1), F.radians(lon2 - lon1)
    a = F.sin(dlat / 2) ** 2 + F.cos(F.radians(lat1)) * F.cos(F.radians(lat2)) * F.sin(dlon / 2) ** 2
    return F.round(2 * r * F.asin(F.sqrt(a)), 1)


# =============================================================== facts
def build_fact_transaction(tx, dims):
    d = dims
    f = tx.filter(F.col("is_history") == 0)
    f = (f.withColumn("txn_date", F.to_date("txn_ts"))
          .withColumn("date_key", F.date_format("txn_ts", "yyyyMMdd").cast("int"))
          .withColumn("time_key", (F.hour("txn_ts") * 100 + F.minute("txn_ts")).cast("int")))

    # degenerate dimension: a readable transaction number that lives only in the fact table
    seq = F.row_number().over(Window.partitionBy("user_id", "card_index", "txn_ts").orderBy("merchant_id", "amount"))
    f = f.withColumn("transaction_id", F.format_string(
        "U%04d-C%d-%s-%d", "user_id", "card_index", F.date_format("txn_ts", "yyyyMMddHHmm"), seq))

    f = f.join(F.broadcast(d["dim_channel"].select(F.col("channel_name").alias("channel"), "channel_key")), "channel")
    f = f.join(F.broadcast(d["dim_error"].select("error_key", *ERR)), ERR)
    loc = d["dim_location"].select("location_sk", F.col("city").alias("l_city"),
                                   F.col("state_or_country").alias("l_state"), F.col("zip").alias("l_zip"),
                                   F.col("latitude").alias("m_lat"), F.col("longitude").alias("m_lon"))
    f = f.join(F.broadcast(loc), (f.merchant_city.eqNullSafe(loc.l_city)) & (f.merchant_state.eqNullSafe(loc.l_state))
               & (f.merchant_zip.eqNullSafe(loc.l_zip)))
    f = f.join(F.broadcast(d["dim_merchant"].select("merchant_sk", "merchant_id", "mcc")), ["merchant_id", "mcc"])

    # SCD2 lookups: pick the version whose effective range contains the transaction date
    cust = d["dim_customer"].select("customer_sk", F.col("user_id").alias("c_uid"),
                                    F.col("effective_from").alias("c_from"), F.col("effective_to").alias("c_to"))
    f = f.join(F.broadcast(cust), (f.user_id == cust.c_uid) & f.txn_date.between(cust.c_from, cust.c_to), "left")
    card = d["dim_card"].select("card_sk", F.col("user_id").alias("k_uid"), F.col("card_index").alias("k_idx"),
                                F.col("effective_from").alias("k_from"), F.col("effective_to").alias("k_to"),
                                F.col("expires_date").alias("k_exp"))
    f = f.join(F.broadcast(card), (f.user_id == card.k_uid) & (f.card_index == card.k_idx)
               & f.txn_date.between(card.k_from, card.k_to), "left")

    f = f.withColumn("distance_from_home_km", haversine_km(F.col("home_lat"), F.col("home_lon"),
                                                           F.col("m_lat"), F.col("m_lon")))
    f = f.withColumn("is_expired_card", (F.col("txn_date") > F.col("k_exp")).cast("int"))
    return f.select(
        "transaction_id",                                               # degenerate dimension
        "date_key", "time_key", "customer_sk", "card_sk", "merchant_sk", "location_sk",
        "channel_key", "error_key",                                     # foreign keys
        "amount", "is_refund", "is_zero_amount",                        # measures
        "is_foreign", "is_channel_conflict", "is_possible_dup", "is_expired_card",
        "prior_txn_count", "amount_zscore", "minutes_since_last_txn",  # behavior features
        "txn_count_24h", "is_new_merchant", "is_new_city", "distance_from_home_km",
        "is_fraud")                                                     # label


def build_fact_customer_daily(fact):
    return fact.groupBy("customer_sk", "date_key").agg(
        F.count("*").alias("txn_count"),
        F.round(F.sum("amount"), 2).alias("total_amount"),
        F.round(F.max("amount"), 2).alias("max_amount"),
        F.sum("is_fraud").alias("fraud_count"),
        F.sum("is_foreign").alias("foreign_count"),
        F.sum("is_refund").alias("refund_count"),
        F.sum("is_new_merchant").alias("new_merchant_count"),
    )


# =============================================================== report
def dwh_report(t, out_dir, runtime):
    f = t["fact_transaction"]
    rep = ["# DWH Build Report", "", f"_Generated {time.strftime('%Y-%m-%d %H:%M')}_", "",
           "## Row counts", md_table(["Table", "Rows"], [(k, v.count()) for k, v in t.items()]), ""]

    nulls = f.agg(*[F.sum(F.col(c).isNull().cast("int")).alias(c) for c in
                    ["customer_sk", "card_sk", "merchant_sk", "location_sk", "channel_key", "error_key",
                     "date_key", "time_key"]]).collect()[0].asDict()
    dup_ids = f.count() - f.select("transaction_id").distinct().count()
    rep += ["## Integrity checks (all must be 0)",
            md_table(["Check", "Value"], [(f"fact rows with NULL {k}", v) for k, v in nulls.items()]
                     + [("duplicate transaction_id", dup_ids)]), ""]

    cv = (t["dim_customer"].groupBy("user_id").count().groupBy(F.col("count").alias("versions"))
          .agg(F.count("*").alias("customers")).orderBy("versions").collect())
    kv = t["dim_card"].groupBy("version").count().orderBy("version").collect()
    mv = (t["dim_merchant"].groupBy("previous_activity_level", "current_activity_level").count()
          .orderBy(F.desc("count")).limit(10).collect())
    rep += ["## SCD Type 2 - customer versions per customer", md_table(["Versions", "Customers"],
                                                                     [(r[0], r[1]) for r in cv]), "",
            "## SCD Type 2 - card versions", md_table(["Version", "Cards"], [(r[0], r[1]) for r in kv]), "",
            "## SCD Type 3 - merchant activity (previous -> current)",
            md_table(["Previous (2018)", "Current (2019)", "Merchants"], [(r[0], r[1], r[2]) for r in mv]), ""]

    unk = t["dim_merchant"].filter("mcc_category = 'Unknown'").select("mcc").distinct().count()
    reg = (f.join(t["dim_location"], "location_sk").groupBy("region")
           .agg(F.count("*").alias("rows"), F.sum("is_fraud").alias("fraud")).orderBy(F.desc("rows")).collect())
    rep += [f"## Enrichment coverage", f"- MCC codes with no reference match: **{unk}**", "",
            md_table(["Region", "Rows", "Fraud", "Fraud %"],
                     [(r[0], r[1], r[2], round(100 * r[2] / r[1], 3)) for r in reg]), ""]

    feats = []
    for c in ["is_new_merchant", "is_new_city", "is_foreign", "is_expired_card"]:
        for r in f.groupBy(c).agg(F.count("*").alias("n"), F.sum("is_fraud").alias("fr")).orderBy(c).collect():
            feats.append((c, r[0], r[1], r[2], round(100 * r[2] / r[1], 3)))
    z = (f.withColumn("zbin", F.when(F.col("amount_zscore").isNull(), "no history")
                      .when(F.col("amount_zscore") < 1, "< 1").when(F.col("amount_zscore") < 3, "1 - 3")
                      .otherwise(">= 3"))
         .groupBy("zbin").agg(F.count("*").alias("n"), F.sum("is_fraud").alias("fr")).orderBy("zbin").collect())
    feats += [("amount_zscore", r[0], r[1], r[2], round(100 * r[2] / r[1], 3)) for r in z]
    rep += ["## First look at behavior features vs fraud (evidence for H2/H3)",
            md_table(["Feature", "Value", "Rows", "Fraud", "Fraud %"], feats), "",
            f"_Runtime: {runtime:,.0f}s_"]

    path = os.path.join(out_dir, "dwh_report.md")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(rep))
    print("\n".join(rep))
    print(f"\nSaved -> {path}")


# =============================================================== main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--staging", default="data/staging")
    ap.add_argument("--reference", default="data/reference")
    ap.add_argument("--out", default="data/dwh")
    ap.add_argument("--report", default="reports/dwh")
    ap.add_argument("--skip-db", action="store_true")
    a = ap.parse_args()
    os.makedirs(a.report, exist_ok=True)
    start = time.time()

    b = SparkSession.builder.appName("tabformer-dwh")
    if not a.skip_db:
        b = b.config("spark.jars.packages", "org.postgresql:postgresql:42.7.4")
    spark = (b.config("spark.sql.shuffle.partitions", "64")
              .config("spark.sql.session.timeZone", "UTC")
              .config("spark.driver.memory", os.getenv("SPARK_DRIVER_MEMORY", "6g"))
              .getOrCreate())
    spark.sparkContext.setLogLevel("WARN")

    tx = spark.read.parquet(f"{a.staging}/transactions")
    users = spark.read.parquet(f"{a.staging}/users").cache()
    cards = spark.read.parquet(f"{a.staging}/cards").cache()
    rd = lambda n: spark.read.csv(f"{a.reference}/{n}", header=True, inferSchema=True)
    mcc = rd("mcc_codes.csv").withColumn("mcc", F.col("mcc").cast("int"))
    zip_geo = rd("zip_geo.csv").withColumn("zip", F.lpad(F.col("zip").cast("string"), 5, "0"))
    holidays, state_region = rd("us_holidays.csv"), rd("state_region.csv")

    print("building dimensions ...")
    dims = {
        "dim_date": build_dim_date(spark, holidays),
        "dim_time": build_dim_time(spark),
        "dim_channel": build_dim_channel(tx),
        "dim_error": build_dim_error(tx),
        "dim_location": build_dim_location(tx, zip_geo, state_region),
        "dim_merchant": build_dim_merchant(tx, mcc),
        "dim_customer": build_dim_customer(users, tx),
        "dim_card": build_dim_card(cards),
    }
    dims = {k: v.cache() for k, v in dims.items()}
    for k, v in dims.items():
        print(f"  {k}: {v.count():,}")

    print("computing behavior features + fact_transaction ...")
    tx_feat = add_behavior_features(tx, users)
    fact = build_fact_transaction(tx_feat, dims)
    fact.write.mode("overwrite").parquet(f"{a.out}/fact_transaction")      # materialise once
    fact = spark.read.parquet(f"{a.out}/fact_transaction")
    daily = build_fact_customer_daily(fact)

    tables = {**dims, "fact_transaction": fact, "fact_customer_daily": daily}
    for k, v in tables.items():
        if k != "fact_transaction":
            v.write.mode("overwrite").parquet(f"{a.out}/{k}")

    if not a.skip_db:
        url = os.getenv("PG_URL", "jdbc:postgresql://postgres:5432/fraud_dwh")
        props = {"user": os.getenv("PG_USER", "dwh"), "password": os.getenv("PG_PASSWORD", "dwh"),
                 "driver": "org.postgresql.Driver", "batchsize": "20000", "reWriteBatchedInserts": "true"}
        for k, v in tables.items():
            t0 = time.time()
            v.repartition(8).write.jdbc(url, f"dwh.{k}", mode="overwrite", properties=props)
            print(f"  wrote dwh.{k} in {time.time() - t0:,.0f}s")

    dwh_report(tables, a.report, time.time() - start)
    spark.stop()


if __name__ == "__main__":
    main()
