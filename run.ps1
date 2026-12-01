# Fraud Intelligence Warehouse - one entry point for every task.
# Usage (PowerShell, from the repo folder):
#   .\run.ps1 setup       start the containers and install the Python packages
#   .\run.ps1 pipeline    audit -> staging -> star schema -> OLAP benchmark -> data marts   (-SkipAudit to skip the audit)
#   .\run.ps1 marts       rebuild only the data marts (mart schema)
#   .\run.ps1 mining      tuning, evaluation, explanation, clustering, drift, model comparison (slow)
#   .\run.ps1 score       write the alert queue the dashboard's Detect page reads
#   .\run.ps1 test        run the 59 automated tests inside Docker
#   .\run.ps1 demo        start everything and open the dashboard (default)
#   .\run.ps1 stop        stop the containers (data is kept)
# If Windows blocks the script, use run.cmd <task> instead (same tasks). macOS/Linux: ./run.sh <task>

param(
    [Parameter(Position = 0)]
    [ValidateSet("setup", "pipeline", "marts", "mining", "score", "test", "demo", "stop")]
    [string]$Task = "demo",
    [switch]$SkipAudit
)

$ErrorActionPreference = "Continue"
Set-Location $PSScriptRoot
New-Item -ItemType Directory -Force -Path reports | Out-Null
$log = "reports/run.log"
$jdbc = "--packages org.postgresql:postgresql:42.7.4"
$spark = "docker exec -w /home/jovyan/work fraud-spark"
$params = "reports/mining/best_params.json"

function Check-Docker {
    docker info *> $null
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Docker is not running. Start Docker Desktop, wait until it shows 'Engine running', then run this again." -ForegroundColor Red
        exit 1
    }
}

function Show-Urls {
    Write-Host ""
    Write-Host "Dashboard     http://localhost:8501" -ForegroundColor Green
    Write-Host "Jupyter       http://localhost:8888   (token: itcs544)"
    Write-Host "PostgreSQL    localhost:5432          (database fraud_dwh, user dwh, password dwh)"
    Write-Host "Spark UI      http://localhost:4040   (only while a Spark job runs)"
}

function Step($name, $command) {
    Write-Host "`n>>> $name" -ForegroundColor Cyan
    $t0 = Get-Date
    Invoke-Expression $command
    if ($LASTEXITCODE -ne 0) {
        "FAILED  $name (exit code $LASTEXITCODE)" | Tee-Object -FilePath $log -Append
        throw "Step failed: $name"
    }
    $sec = [math]::Round(((Get-Date) - $t0).TotalSeconds)
    "OK      $name  ($sec s)" | Tee-Object -FilePath $log -Append
}

function Setup {
    Step "Start containers" "docker compose up -d --build"
    Step "Install Python packages" "$spark pip install -q -r requirements-spark.txt"
    Show-Urls
}

function Pipeline {
    if (-not $SkipAudit) { Step "Raw data audit" "$spark spark-submit src/audit/data_audit.py" }
    Step "Staging ETL" "$spark spark-submit $jdbc src/etl/01_staging.py"
    Step "Reset DWH physical design" "Get-Content sql/ddl/00_reset.sql | docker exec -i fraud-postgres psql -q -U dwh -d fraud_dwh"
    Step "Build star schema" "$spark spark-submit $jdbc src/etl/02_build_dwh.py"
    Step "OLAP benchmark" "$spark python src/olap/benchmark.py"
    Marts
}

function Marts {
    Step "Build data marts" "Get-Content sql/ddl/04_marts.sql | docker exec -i fraud-postgres psql -q -v ON_ERROR_STOP=1 -U dwh -d fraud_dwh"
}

function Mining {
    Step "Tune XGBoost (time-series CV)" "$spark python src/mining/tune.py data/dwh reports/mining"
    Step "Final evaluation" "$spark python src/mining/evaluate_final.py data/dwh reports/mining"
    Step "Scalability, latency, SHAP, rules" "$spark python src/mining/scale_explain.py data/dwh reports/mining"
    Step "Clustering" "$spark python src/mining/cluster.py data/dwh reports/mining/cluster 3"
    Step "Rolling retrain" "$spark python src/mining/drift.py data/dwh reports/mining/drift $params"
    Step "Model comparison" "$spark python src/mining/compare_models.py data/dwh reports/mining/drift $params"
    Step "Robustness (5 seeds)" "$spark python src/mining/robust.py data/dwh reports/mining/drift $params"
    Step "Ensemble" "$spark python src/mining/ensemble.py data/dwh reports/mining/drift $params"
    Step "Figures" "$spark python src/mining/figures.py data/dwh reports/mining"
}

function Score {
    Step "Score alert queue" "$spark python src/mining/score_alerts.py data/dwh reports/alerts $params"
}

function Test {
    $py = 'export PYTHONPATH=$SPARK_HOME/python:$(ls $SPARK_HOME/python/lib/py4j-*.zip); python -m pytest tests -q -p no:cacheprovider --junitxml=reports/mining/tests_junit_docker.xml'
    Step "Tests" "$spark bash -c '$py'"
}

function Demo {
    Setup
    if (-not (Test-Path "reports/alerts/alerts.csv")) { Score }
    Start-Process "http://localhost:8501"
}

Check-Docker
"=== $Task $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') ===" | Tee-Object -FilePath $log -Append
switch ($Task) {
    "setup"    { Setup }
    "pipeline" { Pipeline }
    "marts"    { Marts }
    "mining"   { Mining }
    "score"    { Score }
    "test"     { Test }
    "demo"     { Demo }
    "stop"     { Step "Stop containers" "docker compose stop" }
}
