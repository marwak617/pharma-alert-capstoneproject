"""Teste les 7 outils SQL sans LLM : python scripts/smoke_test.py metformin"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from mcp_server import queries as q  # noqa: E402

nom = sys.argv[1] if len(sys.argv) > 1 else "metformin"
show = lambda t, x: print(f"\n== {t}\n{json.dumps(x, indent=2, ensure_ascii=False)[:1200]}")

d = q.donnees_disponibles(); show("donnees_disponibles", d)
an = d["derniere_annee_complete"]
r = q.resoudre_medicament(nom); show("resoudre_medicament", r)
sub = r[0]["substance"]
h = q.trouver_hausses(sub, an); show("trouver_hausses", h)
eff = h[0]["effet"]
show("evaluer_risque", q.evaluer_risque(sub, eff, an))
show("comparer_au_marche", q.comparer_au_marche(sub, eff, an))
show("detail_effet", q.detail_effet(sub, eff, an - 1))
show("exemples_rapports", q.exemples_rapports(sub, eff, an))
