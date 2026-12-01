# Data

Nothing in this folder is committed except `reference/` (small public lookup tables).

| Folder | What | How to get it |
|---|---|---|
| `raw/` | IBM TabFormer credit-card transactions (24.4M rows, ~2.2 GB) | Kaggle: [ealtman2019/credit-card-transactions](https://www.kaggle.com/datasets/ealtman2019/credit-card-transactions), unzip here: `credit_card_transactions-ibm_v2.csv`, `sd254_users.csv`, `sd254_cards.csv` |
| `reference/` | MCC codes, US zip coordinates, US holidays, Census regions | committed; rebuild with `src/reference/build_reference.py` |
| `staging/` | cleaned Parquet from the staging ETL | `.\run.ps1 pipeline` |
| `dwh/` | star-schema Parquet (same tables as PostgreSQL), read by mining | `.\run.ps1 pipeline` |

With Kaggle CLI: `kaggle datasets download -d ealtman2019/credit-card-transactions -p data/raw --unzip`
