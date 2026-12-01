import os
import shutil
import subprocess
import sys

SOURCE = 'fillcolor="#F1EFE8" color="#5F5E5A"'
AUDIT = 'fillcolor="#FAEEDA" color="#854F0B"'
CORE = 'fillcolor="#EEEDFE" color="#534AB7"'
MART = 'fillcolor="#E6F1FB" color="#185FA5"'
MINE = 'fillcolor="#E1F5EE" color="#0F6E56"'
APP = 'fillcolor="#FCEBEB" color="#A32D2D"'

DOT = f"""digraph architecture {{
  graph [rankdir=LR nodesep=0.35 ranksep=0.7 fontname="Helvetica" bgcolor="white" pad=0.3];
  node [shape=box style="rounded,filled" fontname="Helvetica" fontsize=13 margin="0.18,0.1"];
  edge [color="#5F5E5A" penwidth=1.2 arrowsize=0.8 fontname="Helvetica" fontsize=11];

  subgraph cluster_sources {{
    label=<<b>Sources (raw)</b>> fontsize=14 style="rounded,dashed" color="#888780" margin=16;
    tx    [label="Transactions CSV\\n24.4M rows" {SOURCE}];
    users [label="Users CSV\\n2,000" {SOURCE}];
    cards [label="Cards CSV\\n6,146" {SOURCE}];
    ref   [label="Reference data\\nMCC · zip · holidays · regions" {SOURCE}];
  }}

  audit   [label="Step 0  Audit\\n(PySpark, read-only)" {AUDIT}];
  staging [label="Step 1  Staging\\n(PySpark)\\nclean · dedupe · hash PII\\nimpute · integrity" {CORE}];
  dwh     [label="Step 2  DWH (PostgreSQL)\\nstar schema · SCD2/3\\nsurrogate keys\\nbehavior features" {CORE}];
  olap    [label="Step 3  OLAP\\n5 queries · indexes\\npartitions · MVs" {CORE}];
  marts   [label="Step 4  Data marts\\nfraud_monthly\\ncustomer_risk_profile\\nmerchant_risk" {MART}];
  mining  [label="Step 5  Mining layer\\nXGBoost · Isolation Forest\\nK-Means · retraining\\nSHAP · rules" {MINE}];
  alerts  [label="Alert queue\\ntop risks per day\\n+ SHAP reasons" {MINE}];
  app     [label="Dashboard (Streamlit)\\npipeline · OLAP · customers\\nmining · detect · insights" {APP}];

  tx -> audit [style=dashed];
  audit -> staging [style=dashed label="rules"];
  tx -> staging; users -> staging; cards -> staging;
  ref -> dwh;
  staging -> dwh;
  dwh -> olap; dwh -> marts; dwh -> mining [label="Parquet"];
  mining -> alerts;
  olap -> app; marts -> app; alerts -> app;
  {{ rank=same; olap; marts; mining }}
}}
"""


def main(out_dir):
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "pipeline.dot")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(DOT)
    if shutil.which("dot") is None:
        print("Graphviz not found: wrote", path)
        return
    subprocess.run(["dot", "-Tpng", "-Gdpi=170", path, "-o", os.path.join(out_dir, "pipeline.png")], check=True)
    subprocess.run(["dot", "-Tsvg", path, "-o", os.path.join(out_dir, "pipeline.svg")], check=True)
    print("wrote pipeline.png and pipeline.svg to", out_dir)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "docs/figures")
