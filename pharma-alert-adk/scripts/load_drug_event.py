"""Charge les rapports FAERS (openFDA, fichiers JSON zippés) dans TON BigQuery : table drug_event_raw.

Usage :  python scripts/load_drug_event.py                  (3 dernières années)
         python scripts/load_drug_event.py --depuis-annee 2025
         python scripts/load_drug_event.py --yes            (sans confirmation)
         python scripts/load_drug_event.py --reprendre      (après une coupure : saute les trimestres faits)
Ne garde que les champs utiles (schéma réduit) pour limiter le volume.
"""
import argparse
import datetime
import json
import os
import re
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from collections import defaultdict
from pathlib import Path

from dotenv import load_dotenv
from google.cloud import bigquery

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / "alerte_pharmacovigilance" / ".env")

MANIFEST = "https://api.fda.gov/download.json"
S = bigquery.SchemaField
SCHEMA = [
    S("safetyreportid", "STRING"), S("receivedate", "STRING"), S("serious", "STRING"),
    S("seriousnessdeath", "STRING"), S("seriousnesshospitalization", "STRING"),
    S("patient", "RECORD", fields=[
        S("patientonsetage", "STRING"), S("patientsex", "STRING"),
        S("drug", "RECORD", mode="REPEATED", fields=[
            S("medicinalproduct", "STRING"), S("drugcharacterization", "STRING"),
            S("openfda", "RECORD", fields=[
                S("generic_name", "STRING", mode="REPEATED"),
                S("pharm_class_epc", "STRING", mode="REPEATED")])]),
        S("reaction", "RECORD", mode="REPEATED", fields=[S("reactionmeddrapt", "STRING")])]),
]


def _get(url, dest=None):
    req = urllib.request.Request(url, headers={"User-Agent": "pharma-alert-adk"})
    with urllib.request.urlopen(req, timeout=300) as r:
        if dest is None:
            return r.read()
        with open(dest, "wb") as f:
            while chunk := r.read(1 << 20):
                f.write(chunk)


STATE = ROOT / "scripts" / ".load_state.json"


def fetch_part(url, zp, essais=8):
    """Télécharge + décompresse + lit un fichier, avec nouvelles tentatives (coupures réseau, DNS...)."""
    for i in range(1, essais + 1):
        try:
            _get(url, zp)
            with zipfile.ZipFile(zp) as z:
                return json.loads(z.read(z.namelist()[0]))
        except (urllib.error.URLError, OSError, TimeoutError, zipfile.BadZipFile, json.JSONDecodeError) as e:
            if i == essais:
                raise
            attente = min(60, 5 * 2 ** (i - 1))
            print(f"    ! échec ({type(e).__name__}) - nouvelle tentative {i}/{essais - 1} dans {attente}s")
            time.sleep(attente)


def find_event_files(node, out):
    """Parcourt le manifeste sans supposer sa structure exacte."""
    if isinstance(node, dict):
        f = node.get("file")
        if isinstance(f, str) and "/drug/event/" in f:
            out.append({"url": f, "size_mb": float(node.get("size_mb") or 0)})
        for v in node.values():
            find_event_files(v, out)
    elif isinstance(node, list):
        for v in node:
            find_event_files(v, out)


def _s(x):
    return None if x is None else str(x)


def trim(r):
    p = r.get("patient") or {}
    drugs = []
    for d in p.get("drug") or []:
        o = d.get("openfda") or {}
        drugs.append({
            "medicinalproduct": _s(d.get("medicinalproduct")),
            "drugcharacterization": _s(d.get("drugcharacterization")),
            "openfda": {"generic_name": [str(x) for x in o.get("generic_name") or []],
                        "pharm_class_epc": [str(x) for x in o.get("pharm_class_epc") or []]}})
    return {
        "safetyreportid": _s(r.get("safetyreportid")), "receivedate": _s(r.get("receivedate")),
        "serious": _s(r.get("serious")), "seriousnessdeath": _s(r.get("seriousnessdeath")),
        "seriousnesshospitalization": _s(r.get("seriousnesshospitalization")),
        "patient": {"patientonsetage": _s(p.get("patientonsetage")), "patientsex": _s(p.get("patientsex")),
                    "drug": drugs,
                    "reaction": [{"reactionmeddrapt": _s(x.get("reactionmeddrapt"))}
                                 for x in p.get("reaction") or []]}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--depuis-annee", type=int, default=datetime.date.today().year - 2)
    ap.add_argument("--yes", action="store_true")
    ap.add_argument("--reprendre", action="store_true",
                    help="reprend après une interruption : saute les trimestres déjà chargés")
    a = ap.parse_args()

    project = os.environ["GOOGLE_CLOUD_PROJECT"]
    table = f"{project}.{os.getenv('BQ_DATASET', 'pharmacovigilance')}.drug_event_raw"
    client = bigquery.Client(project=project, location="US")

    print("Lecture du manifeste openFDA...")
    files = []
    find_event_files(json.loads(_get(MANIFEST)), files)
    quarters = defaultdict(list)
    for f in files:
        m = re.search(r"/drug/event/(\d{4})q(\d)/", f["url"])
        if m and int(m.group(1)) >= a.depuis_annee:
            quarters[(int(m.group(1)), int(m.group(2)))].append(f)
    if not quarters:
        raise SystemExit("Aucun fichier trouvé : le manifeste a peut-être changé (voir open.fda.gov/apis/downloads).")

    total_mb = sum(f["size_mb"] for fs in quarters.values() for f in fs)
    n_files = sum(len(fs) for fs in quarters.values())
    print(f"{len(quarters)} trimestres, {n_files} fichiers, ~{total_mb:,.0f} Mo à télécharger.")
    if not a.yes and input("Continuer ? (o/n) ").strip().lower() not in ("o", "oui", "y", "yes"):
        raise SystemExit("Annulé.")

    if not a.reprendre and STATE.exists():
        STATE.unlink()
    done = set(json.loads(STATE.read_text())) if a.reprendre and STATE.exists() else set()
    first = not done
    for (y, q), fs in sorted(quarters.items()):
        if f"{y}q{q}" in done:
            print(f"--- {y} T{q} : déjà chargé, ignoré")
            continue
        print(f"--- {y} T{q} ({len(fs)} fichiers)")
        with tempfile.TemporaryDirectory() as tmp:
            nd = Path(tmp) / "part.ndjson"
            n = 0
            with open(nd, "w", encoding="utf-8") as out:
                for i, f in enumerate(fs, 1):
                    zp = Path(tmp) / "d.zip"
                    data = fetch_part(f["url"], zp)
                    for rec in data.get("results", []):
                        out.write(json.dumps(trim(rec), ensure_ascii=False) + "\n")
                        n += 1
                    zp.unlink()
                    print(f"    fichier {i}/{len(fs)} : {n:,} rapports cumulés")
            cfg = bigquery.LoadJobConfig(
                source_format=bigquery.SourceFormat.NEWLINE_DELIMITED_JSON, schema=SCHEMA,
                ignore_unknown_values=True,
                write_disposition="WRITE_TRUNCATE" if first else "WRITE_APPEND")
            with open(nd, "rb") as fh:
                client.load_table_from_file(fh, table, job_config=cfg).result()
            first = False
            done.add(f"{y}q{q}")
            STATE.write_text(json.dumps(sorted(done)))
    n = list(client.query(f"SELECT COUNT(*) AS n FROM `{table}`").result())[0].n
    print(f"Terminé : {table} = {n:,} rapports")


if __name__ == "__main__":
    main()
