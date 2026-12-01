#!/usr/bin/env bash
# Fraud Intelligence Warehouse - one entry point for every task (macOS / Linux).
# Usage: ./run.sh setup | pipeline | marts | mining | score | test | demo | stop      (add --skip-audit to pipeline)
set -uo pipefail
cd "$(dirname "$0")"
TASK="${1:-demo}"
SKIP_AUDIT="${2:-}"
LOG=reports/run.log
JDBC="--packages org.postgresql:postgresql:42.7.4"
PARAMS=reports/mining/best_params.json
mkdir -p reports

spark() { docker exec -w /home/jovyan/work fraud-spark "$@"; }

step() {
  local name="$1"; shift
  echo; echo ">>> $name"
  local t0; t0=$(date +%s)
  if "$@"; then
    echo "OK      $name  ($(( $(date +%s) - t0 )) s)" | tee -a "$LOG"
  else
    echo "FAILED  $name" | tee -a "$LOG"; exit 1
  fi
}

check_docker() {
  if ! docker info > /dev/null 2>&1; then
    echo "Docker is not running. Start Docker Desktop (or the Docker service) and run this again."; exit 1
  fi
}

show_urls() {
  echo
  echo "Dashboard     http://localhost:8501"
  echo "Jupyter       http://localhost:8888   (token: itcs544)"
  echo "PostgreSQL    localhost:5432          (database fraud_dwh, user dwh, password dwh)"
  echo "Spark UI      http://localhost:4040   (only while a Spark job runs)"
}

reset_dwh() { docker exec -i fraud-postgres psql -q -U dwh -d fraud_dwh < sql/ddl/00_reset.sql; }
build_marts() { docker exec -i fraud-postgres psql -q -v ON_ERROR_STOP=1 -U dwh -d fraud_dwh < sql/ddl/04_marts.sql; }

run_tests() {
  spark bash -c 'export PYTHONPATH=$SPARK_HOME/python:$(ls $SPARK_HOME/python/lib/py4j-*.zip); python -m pytest tests -q -p no:cacheprovider --junitxml=reports/mining/tests_junit_docker.xml'
}

setup() {
  step "Start containers" docker compose up -d --build
  step "Install Python packages" spark pip install -q -r requirements-spark.txt
  show_urls
}

pipeline() {
  [ "$SKIP_AUDIT" = "--skip-audit" ] || step "Raw data audit" spark spark-submit src/audit/data_audit.py
  step "Staging ETL" spark spark-submit $JDBC src/etl/01_staging.py
  step "Reset DWH physical design" reset_dwh
  step "Build star schema" spark spark-submit $JDBC src/etl/02_build_dwh.py
  step "OLAP benchmark" spark python src/olap/benchmark.py
  marts
}

marts() { step "Build data marts" build_marts; }

mining() {
  step "Tune XGBoost (time-series CV)" spark python src/mining/tune.py data/dwh reports/mining
  step "Final evaluation" spark python src/mining/evaluate_final.py data/dwh reports/mining
  step "Scalability, latency, SHAP, rules" spark python src/mining/scale_explain.py data/dwh reports/mining
  step "Clustering" spark python src/mining/cluster.py data/dwh reports/mining/cluster 3
  step "Rolling retrain" spark python src/mining/drift.py data/dwh reports/mining/drift "$PARAMS"
  step "Model comparison" spark python src/mining/compare_models.py data/dwh reports/mining/drift "$PARAMS"
  step "Robustness (5 seeds)" spark python src/mining/robust.py data/dwh reports/mining/drift "$PARAMS"
  step "Ensemble" spark python src/mining/ensemble.py data/dwh reports/mining/drift "$PARAMS"
  step "Figures" spark python src/mining/figures.py data/dwh reports/mining
}

score() { step "Score alert queue" spark python src/mining/score_alerts.py data/dwh reports/alerts "$PARAMS"; }

demo() {
  setup
  [ -f reports/alerts/alerts.csv ] || score
  (command -v open > /dev/null && open http://localhost:8501) || (command -v xdg-open > /dev/null && xdg-open http://localhost:8501) || true
}

check_docker
echo "=== $TASK $(date '+%Y-%m-%d %H:%M:%S') ===" | tee -a "$LOG"
case "$TASK" in
  setup) setup ;;
  pipeline) pipeline ;;
  marts) marts ;;
  mining) mining ;;
  score) score ;;
  test) step "Tests" run_tests ;;
  demo) demo ;;
  stop) step "Stop containers" docker compose stop ;;
  *) echo "Unknown task: $TASK (use setup, pipeline, marts, mining, score, test, demo or stop)"; exit 1 ;;
esac
