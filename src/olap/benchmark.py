"""
ITCS544 Fraud Intelligence Warehouse - Step 3: OLAP queries + performance benchmark
==================================================================================
Runs the 5 OLAP queries in sql/olap/ under three physical designs and times them:

    A  baseline      : tables exactly as loaded (no keys, no indexes)
    B  keys+indexes  : sql/ddl/02_keys_indexes.sql  (PK, FK, B-tree indexes)
    C  partition+MV  : sql/ddl/03_partition_mv.sql  (yearly partitions + materialized views)

Each query: 1 warm-up run + 3 timed runs -> median. Also saves EXPLAIN ANALYZE plans
and the query answers (evidence for H1).

Outputs (reports/olap/):
    benchmark.md          timing table, speed-ups, build cost, storage cost
    results/qN_*.csv      answer of each query
    plans/<cfg>_qN.txt    EXPLAIN (ANALYZE, BUFFERS) per configuration

Run (inside Docker):
    docker exec fraud-spark pip install psycopg2-binary       # once
    docker exec -it fraud-spark python src/olap/benchmark.py
"""
import argparse
import csv
import os
import statistics
import time

import psycopg2

QUERIES = [  # (id, file for A/B, file for C, uses partitioned fact in C)
    ("q1", "q1_rollup.sql", "q1_rollup_mv.sql", False),
    ("q2", "q2_cube.sql", "q2_cube_mv.sql", False),
    ("q3", "q3_slice_dice.sql", "q3_slice_dice.sql", True),
    ("q4", "q4_pivot.sql", "q4_pivot.sql", True),
    ("q5", "q5_window.sql", "q5_window.sql", False),
]
NAMES = {"q1": "Roll-up (year>quarter>month)", "q2": "Cube (region x category x channel)",
         "q3": "Slice & dice (online, night, high spenders)", "q4": "Pivot (category x channel)",
         "q5": "Window (spend vs own 30-day avg)"}
CONFIGS = [("A", "Baseline: no keys/indexes"), ("B", "PK + FK + indexes"),
           ("C", "Partitions + materialized views")]


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def run_script(conn, path):
    t0 = time.perf_counter()
    with conn.cursor() as cur:
        cur.execute(read(path))
    conn.commit()
    return time.perf_counter() - t0


def time_query(conn, sql, runs):
    with conn.cursor() as cur:
        cur.execute(sql)                       # warm-up (fills the cache, like a real session)
        cols = [d[0] for d in cur.description]
        rows = cur.fetchall()
        times = []
        for _ in range(runs):
            t0 = time.perf_counter()
            cur.execute(sql)
            cur.fetchall()
            times.append((time.perf_counter() - t0) * 1000)
        cur.execute("EXPLAIN (ANALYZE, BUFFERS) " + sql)
        plan = "\n".join(r[0] for r in cur.fetchall())
    return statistics.median(times), cols, rows, plan


def sizes(conn):
    """Size per table; a partitioned table is reported as the sum of its partitions."""
    q = """SELECT c.relname, c.relkind,
                  CASE WHEN c.relkind = 'p'
                       THEN (SELECT COALESCE(SUM(pg_total_relation_size(i.inhrelid)), 0)
                             FROM pg_inherits i WHERE i.inhparent = c.oid)
                       ELSE pg_total_relation_size(c.oid) END AS total,
                  CASE WHEN c.relkind = 'p'
                       THEN (SELECT COALESCE(SUM(pg_indexes_size(i.inhrelid)), 0)
                             FROM pg_inherits i WHERE i.inhparent = c.oid)
                       ELSE pg_indexes_size(c.oid) END AS idx
           FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
           WHERE n.nspname = 'dwh' AND c.relkind IN ('r', 'm', 'p') AND NOT c.relispartition
           ORDER BY total DESC"""
    with conn.cursor() as cur:
        cur.execute(q)
        return cur.fetchall()


def mb(b):
    return f"{b / 1024 / 1024:,.1f} MB"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default=os.getenv("PG_HOST", "postgres"))
    ap.add_argument("--port", default=os.getenv("PG_PORT", "5432"))
    ap.add_argument("--db", default="fraud_dwh")
    ap.add_argument("--user", default=os.getenv("PG_USER", "dwh"))
    ap.add_argument("--password", default=os.getenv("PG_PASSWORD", "dwh"))
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--out", default="reports/olap")
    a = ap.parse_args()
    for d in ("results", "plans"):
        os.makedirs(os.path.join(a.out, d), exist_ok=True)

    conn = psycopg2.connect(host=a.host, port=a.port, dbname=a.db, user=a.user, password=a.password)
    timings, build = {}, {}

    print("reset to configuration A ...")
    run_script(conn, "sql/ddl/00_reset.sql")
    with conn.cursor() as cur:
        cur.execute("ANALYZE")
    conn.commit()

    for cfg, label in CONFIGS:
        if cfg == "B":
            print("building keys + indexes ...")
            build["B"] = run_script(conn, "sql/ddl/02_keys_indexes.sql")
        if cfg == "C":
            print("building partitions + materialized views ...")
            build["C"] = run_script(conn, "sql/ddl/03_partition_mv.sql")
        print(f"== configuration {cfg}: {label}")
        for qid, f_ab, f_c, use_part in QUERIES:
            sql = read(os.path.join("sql/olap", f_c if cfg == "C" else f_ab))
            if cfg == "C" and use_part:
                sql = sql.replace("dwh.fact_transaction f", "dwh.fact_transaction_p f")
            ms, cols, rows, plan = time_query(conn, sql, a.runs)
            timings[(cfg, qid)] = ms
            print(f"   {qid} {NAMES[qid]:<45} {ms:>10,.1f} ms   ({len(rows)} rows)")
            with open(os.path.join(a.out, "plans", f"{cfg}_{qid}.txt"), "w", encoding="utf-8") as fh:
                fh.write(plan)
            if cfg == "A":
                with open(os.path.join(a.out, "results", f"{qid}_{f_ab[3:-4]}.csv"), "w",
                          newline="", encoding="utf-8") as fh:
                    w = csv.writer(fh)
                    w.writerow(cols)
                    w.writerows(rows)

    rel = sizes(conn)
    conn.close()

    # ------------------------------------------------------------- report
    rep = ["# OLAP Benchmark", "", f"_Generated {time.strftime('%Y-%m-%d %H:%M')}; "
           f"median of {a.runs} runs after 1 warm-up_", "",
           "## Query time (ms)", "",
           "| Query | A: baseline | B: keys+indexes | C: partitions+MV | Speed-up B | Speed-up C |",
           "|---|---|---|---|---|---|"]
    for qid, *_ in QUERIES:
        ta, tb, tc = (timings[(c, qid)] for c in "ABC")
        rep.append(f"| {qid.upper()} {NAMES[qid]} | {ta:,.0f} | {tb:,.0f} | {tc:,.0f} | "
                   f"{ta / tb:,.1f}x | {ta / tc:,.1f}x |")
    tot = {c: sum(timings[(c, q)] for q, *_ in QUERIES) for c in "ABC"}
    rep.append(f"| **Total** | **{tot['A']:,.0f}** | **{tot['B']:,.0f}** | **{tot['C']:,.0f}** | "
               f"**{tot['A'] / tot['B']:,.1f}x** | **{tot['A'] / tot['C']:,.1f}x** |")
    rep += ["", "## Cost of each optimisation", "",
            "| Step | Build time |", "|---|---|",
            f"| B: PK + FK + indexes | {build['B']:,.1f} s |",
            f"| C: partitions + materialized views | {build['C']:,.1f} s |", "",
            "## Storage (schema dwh)", "", "| Object | Type | Total size | Of which indexes |",
            "|---|---|---|---|"]
    kinds = {"r": "table", "m": "materialized view", "p": "partitioned table"}
    for name, kind, total, idx in rel:
        rep.append(f"| {name} | {kinds[kind]} | {mb(total)} | {mb(idx)} |")
    rep += ["", "Plans: `reports/olap/plans/`  ·  Query answers: `reports/olap/results/`"]
    path = os.path.join(a.out, "benchmark.md")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(rep))
    print("\n".join(rep))
    print(f"\nSaved -> {path}")


if __name__ == "__main__":
    main()
