import json
import os
import time
from decimal import Decimal

import pandas as pd
import psycopg2
import streamlit as st

DSN = os.getenv("PG_DSN", "host=postgres port=5432 dbname=fraud_dwh user=dwh password=dwh")
PROJECT = os.getenv("PROJECT_DIR", "/project")


@st.cache_resource
def connection():
    con = psycopg2.connect(DSN, connect_timeout=5)
    con.autocommit = True
    return con


def _execute(sql, params):
    with connection().cursor() as cur:
        cur.execute(sql, params)
        cols = [c.name for c in cur.description]
        return pd.DataFrame(cur.fetchall(), columns=cols)


def _decimals_to_float(df):
    for col in df.columns:
        if df[col].map(lambda v: isinstance(v, Decimal)).any():
            df[col] = df[col].astype(float)
    return df


def query(sql, params=None):
    try:
        df = _execute(sql, params)
    except (psycopg2.OperationalError, psycopg2.InterfaceError):
        connection.clear()
        df = _execute(sql, params)
    return _decimals_to_float(df)


def timed_query(sql, params=None):
    start = time.perf_counter()
    df = query(sql, params)
    return df, (time.perf_counter() - start) * 1000


@st.cache_data(ttl=900, show_spinner=False)
def cached_query(sql, params=None):
    return query(sql, params)


def table_exists(name):
    return query("SELECT to_regclass(%s) IS NOT NULL AS ok", (name,)).ok[0]


def project_path(*parts):
    return os.path.join(PROJECT, *parts)


def read_text(*parts):
    with open(project_path(*parts), encoding="utf-8") as fh:
        return fh.read()


def status():
    try:
        df, ms = timed_query("SELECT split_part(version(), ' ', 2) AS v, "
                             "pg_size_pretty(pg_database_size(current_database())) AS size")
        return True, f"PostgreSQL {df.v[0]} · {df['size'][0]} · {ms:.0f} ms"
    except Exception as exc:
        return False, str(exc).splitlines()[0]


def exists(*parts):
    return os.path.exists(project_path(*parts))


@st.cache_data(show_spinner=False)
def read_csv(*parts):
    return pd.read_csv(project_path(*parts))


@st.cache_data(show_spinner=False)
def read_json(*parts):
    with open(project_path(*parts), encoding="utf-8") as fh:
        return json.load(fh)
