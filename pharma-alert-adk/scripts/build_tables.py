"""Construit dans TON projet : drug_alias_manual -> drug_mapping -> faers_flat."""
import os
from pathlib import Path

from dotenv import load_dotenv
from google.cloud import bigquery

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / "alerte_pharmacovigilance" / ".env")

project = os.environ["GOOGLE_CLOUD_PROJECT"]
dataset = os.getenv("BQ_DATASET", "pharmacovigilance")
ds = f"{project}.{dataset}"
client = bigquery.Client(project=project, location="US")

print(f"[1/3] Chargement des alias manuels -> {ds}.drug_alias_manual")
cfg = bigquery.LoadJobConfig(
    source_format=bigquery.SourceFormat.CSV, skip_leading_rows=1,
    write_disposition="WRITE_TRUNCATE",
    schema=[bigquery.SchemaField(c, "STRING") for c in ("alias", "substance", "classe")])
with open(ROOT / "data" / "alias_manuels.csv", "rb") as f:
    client.load_table_from_file(f, f"{ds}.drug_alias_manual", job_config=cfg).result()

for i, name in enumerate(["01_drug_mapping.sql", "02_faers_flat.sql"], start=2):
    print(f"[{i}/3] {name}")
    sql = (ROOT / "sql" / name).read_text(encoding="utf-8").replace("@@DS@@", ds)
    job = client.query(sql)
    job.result()
    print(f"      {job.total_bytes_billed / 1e9:.1f} Go facturés")

for t in ("drug_mapping", "faers_flat"):
    n = list(client.query(f"SELECT COUNT(*) AS n FROM `{ds}.{t}`").result())[0].n
    print(f"{t}: {n:,} lignes")
