"""Requêtes SQL BigQuery (logique métier). Aucune dépendance MCP : testable seule."""
import json
import os
from pathlib import Path

from dotenv import load_dotenv
from google.cloud import bigquery

load_dotenv(Path(__file__).resolve().parent.parent / "alerte_pharmacovigilance" / ".env")

PROJECT = os.environ["GOOGLE_CLOUD_PROJECT"]
DATASET = os.getenv("BQ_DATASET", "pharmacovigilance")
MAX_BYTES = int(os.getenv("BQ_MAX_BYTES_BILLED", str(20 * 10**9)))
FLAT = f"`{PROJECT}.{DATASET}.faers_flat`"
MAP = f"`{PROJECT}.{DATASET}.drug_mapping`"

_client = None


def _bq():
    global _client
    if _client is None:
        _client = bigquery.Client(project=PROJECT, location="US")
    return _client


def run(sql: str, **params):
    qp = []
    for k, v in params.items():
        t = "BOOL" if isinstance(v, bool) else "INT64" if isinstance(v, int) else "STRING"
        qp.append(bigquery.ScalarQueryParameter(k, t, v))
    cfg = bigquery.QueryJobConfig(query_parameters=qp, maximum_bytes_billed=MAX_BYTES)
    rows = [dict(r) for r in _bq().query(sql, job_config=cfg).result()]
    return json.loads(json.dumps(rows, default=str))


# ---------------------------------------------------------------- outils
def donnees_disponibles():
    r = run(f"SELECT MIN(receive_date) AS debut, MAX(receive_date) AS fin, "
            f"COUNT(DISTINCT report_id) AS n_rapports FROM {FLAT}")[0]
    fin = r["fin"]
    annee, mois = int(fin[:4]), int(fin[5:7])
    r["derniere_annee_complete"] = annee if mois == 12 else annee - 1
    return r


def resoudre_medicament(nom: str, limite: int = 8):
    return run(f"""
        SELECT substance, ANY_VALUE(drug_class) AS classe,
               COUNT(DISTINCT report_id) AS n_rapports,
               ARRAY_AGG(DISTINCT drug_raw LIMIT 5) AS noms_vus
        FROM {FLAT}
        WHERE substance LIKE CONCAT('%', UPPER(@nom), '%')
           OR drug_raw  LIKE CONCAT('%', UPPER(@nom), '%')
        GROUP BY substance ORDER BY n_rapports DESC LIMIT {int(limite)}""", nom=nom)


def trouver_hausses(substance: str, annee: int, top: int = 10, min_rapports: int = 30):
    return run(f"""
        SELECT *, SAFE_DIVIDE(n_annee - n_prec, n_prec) AS variation, n_prec = 0 AS nouveau
        FROM (
          SELECT effet,
            COUNT(DISTINCT IF(EXTRACT(YEAR FROM receive_date) = @annee,     report_id, NULL)) AS n_annee,
            COUNT(DISTINCT IF(EXTRACT(YEAR FROM receive_date) = @annee - 1, report_id, NULL)) AS n_prec
          FROM {FLAT}
          WHERE substance = UPPER(@substance)
            AND receive_date BETWEEN DATE(@annee - 1, 1, 1) AND DATE(@annee, 12, 31)
          GROUP BY effet)
        WHERE n_annee >= @min_rapports
        ORDER BY COALESCE(SAFE_DIVIDE(n_annee - n_prec, n_prec), 999) DESC
        LIMIT {int(top)}""", substance=substance, annee=annee, min_rapports=min_rapports)


def evaluer_risque(substance: str, effet: str, annee: int):
    return run(f"""
        WITH r AS (
          SELECT report_id, LOGICAL_OR(is_serious) AS s, LOGICAL_OR(is_death) AS d,
                 LOGICAL_OR(is_hosp) AS h, ANY_VALUE(age) AS age
          FROM {FLAT}
          WHERE substance = UPPER(@substance) AND effet = UPPER(@effet)
            AND receive_date BETWEEN DATE(@annee, 1, 1) AND DATE(@annee, 12, 31)
          GROUP BY report_id)
        SELECT COUNT(*) AS n_rapports,
               AVG(IF(s, 1, 0)) AS taux_grave,
               AVG(IF(d, 1, 0)) AS taux_deces,
               AVG(IF(h, 1, 0)) AS taux_hospitalisation,
               APPROX_QUANTILES(age, 2)[OFFSET(1)] AS age_median,
               COUNT(*) * (AVG(IF(s, 1, 0)) + AVG(IF(d, 1, 0))) AS score_risque
        FROM r""", substance=substance, effet=effet, annee=annee)


def comparer_au_marche(substance: str, effet: str, annee: int):
    c = run(f"""SELECT drug_class FROM {MAP}
                WHERE substance = UPPER(@substance) AND drug_class IS NOT NULL
                GROUP BY drug_class ORDER BY COUNT(*) DESC LIMIT 1""", substance=substance)
    classe = c[0]["drug_class"] if c else "__AUCUNE__"
    rows = run(f"""
        WITH base AS (
          SELECT report_id, substance, drug_class, effet, EXTRACT(YEAR FROM receive_date) AS an
          FROM {FLAT}
          WHERE receive_date BETWEEN DATE(@annee - 1, 1, 1) AND DATE(@annee, 12, 31)),
        sc AS (
          SELECT 'medicament' AS portee, an, report_id, effet FROM base WHERE substance = UPPER(@substance)
          UNION ALL SELECT 'classe', an, report_id, effet FROM base WHERE drug_class = @classe
          UNION ALL SELECT 'marche', an, report_id, effet FROM base)
        SELECT portee, an,
               COUNT(DISTINCT report_id) AS rapports_total,
               COUNT(DISTINCT IF(effet = UPPER(@effet), report_id, NULL)) AS rapports_effet,
               SAFE_DIVIDE(COUNT(DISTINCT IF(effet = UPPER(@effet), report_id, NULL)),
                           COUNT(DISTINCT report_id)) AS taux_effet
        FROM sc GROUP BY portee, an ORDER BY portee, an""",
        substance=substance, effet=effet, annee=annee, classe=classe)
    return {"classe": None if classe == "__AUCUNE__" else classe, "lignes": rows}


def detail_effet(substance: str, effet: str, depuis_annee: int):
    return run(f"""
        SELECT FORMAT_DATE('%Y-%m', receive_date) AS mois,
               COUNT(DISTINCT report_id) AS n,
               COUNT(DISTINCT IF(is_serious, report_id, NULL)) AS n_graves
        FROM {FLAT}
        WHERE substance = UPPER(@substance) AND effet = UPPER(@effet)
          AND receive_date >= DATE(@depuis_annee, 1, 1)
        GROUP BY mois ORDER BY mois""", substance=substance, effet=effet, depuis_annee=depuis_annee)


def exemples_rapports(substance: str, effet: str, annee: int, limite: int = 5):
    return run(f"""
        WITH ids AS (
          SELECT DISTINCT report_id FROM {FLAT}
          WHERE substance = UPPER(@substance) AND effet = UPPER(@effet) AND is_serious
            AND receive_date BETWEEN DATE(@annee, 1, 1) AND DATE(@annee, 12, 31)
          LIMIT {int(limite)})
        SELECT f.report_id, ANY_VALUE(f.receive_date) AS date_reception,
               ANY_VALUE(f.age) AS age, ANY_VALUE(f.sex) AS sexe,
               LOGICAL_OR(f.is_death) AS deces, LOGICAL_OR(f.is_hosp) AS hospitalisation,
               STRING_AGG(DISTINCT f.substance) AS medicaments_suspects
        FROM {FLAT} f JOIN ids USING (report_id)
        WHERE f.receive_date BETWEEN DATE(@annee, 1, 1) AND DATE(@annee, 12, 31)
        GROUP BY f.report_id""", substance=substance, effet=effet, annee=annee)
