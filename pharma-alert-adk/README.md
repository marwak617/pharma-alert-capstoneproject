# Alerte pharmacovigilance : Google ADK + Gemini + MCP + BigQuery

Question type : « Quels effets indésirables augmentent pour la metformine ? »

```
💬 adk web
   ▼
🤖 SequentialAgent « alerte_pharmacovigilance »
   ├── 🔎 1. Enquêteur ── MCP ──► Serveur MCP (port 8001) ──► 🗄️ BigQuery (TON projet)
   │      écrit {analyse}         ├── donnees_disponibles    → quelle période ?
   │                              ├── resoudre_medicament    → TABLE DE CORRESPONDANCE
   │                              ├── trouver_hausses        → QUOI augmente ?
   │                              ├── evaluer_risque         → QUELLE GRAVITÉ ?
   │                              ├── comparer_au_marche     → MÉDICAMENT, CLASSE OU MARCHÉ ?
   │                              ├── detail_effet           → DEPUIS QUAND ?
   │                              └── exemples_rapports      → DANS QUEL CONTEXTE ?
   ├── 🧑‍⚖️ 2. Comité, tour 1 (ParallelAgent) : pharmacologue / épidémiologiste / clinicien
   │      avis indépendants {avis_*_r1}
   ├── 💬 3. Comité, tour 2 (DÉBAT) : chacun lit les 2 autres, conteste, peut changer d'avis {avis_*_r2}
   ├── 🗳️ 4. VoteAgent (code Python, sans LLM) : vote pondéré par la confiance -> {decision}
   ├── ✍️ 5. Rédacteur : lit {analyse} + {decision_texte}, écrit {note}
   └── ✅ 6. Vérificateur : compare {note} à {analyse} et au vote, corrige, liste ses corrections
```

Source : `bigquery-public-data.fda_drug.drug_event` (FDA FAERS via openFDA), copiée et aplatie dans ton projet.

## Correspondance avec le projet Wells Fargo
| Wells Fargo | Pharmacovigilance |
|---|---|
| Réclamation | Rapport d'effet indésirable (rapport x médicament suspect x effet) |
| Banque | Substance normalisée |
| Produit / problème | Effet indésirable (terme MedDRA) |
| Marché | Classe pharmacologique, puis tous les médicaments |
| Gravité | taux de cas graves + taux de décès, pondérés par le volume |

## Table de correspondance (`drug_mapping`)
`nom brut déclaré -> substance normalisée + classe pharmacologique`
- Automatique : nom le plus fréquent associé dans `openfda.generic_name` / `pharm_class_epc`,
  sels retirés (METFORMIN HYDROCHLORIDE -> METFORMIN).
- Manuelle : `data/alias_manuels.csv` (marques, noms locaux). Les alias manuels priment. Ajoute-en
  autant que tu veux puis relance `build_tables.py`.

## Collaboration entre agents : débat puis vote
1. Tour 1 : 3 experts en parallèle, avis indépendants (verdict, confiance 1-5, argument, question).
2. Tour 2 : débat. Chacun lit les avis des 2 autres, répond, peut changer de verdict.
3. Vote en Python : poids = confiance. Majorité > 50 % du poids sinon « divisé ».
   - égalité ou « divisé » -> A_SURVEILLER + escalade humaine
   - veto de précaution : si le résultat est FAUX_POSITIF mais que le clinicien vote SIGNAL_CONFIRME
     avec confiance >= 4 -> A_SURVEILLER + escalade
   - la décision garde l'historique des votes, qui a changé d'avis, et les opinions minoritaires.
Verdicts : SIGNAL_CONFIRME / A_SURVEILLER / FAUX_POSITIF.

## Mise en route (Windows PowerShell)

### 1. Ton compte Google
```powershell
gcloud auth login
gcloud auth application-default login
gcloud config set project TON_PROJECT_ID
gcloud auth application-default set-quota-project TON_PROJECT_ID
```
Terraform et le code Python utilisent ces identifiants : aucune clé JSON à gérer.

### 2. Terraform (APIs, dataset BigQuery en US, compte de service)
```powershell
cd terraform
copy terraform.tfvars.example terraform.tfvars   # mets ton project_id
terraform init
terraform apply
cd ..
```
Le dataset DOIT être en US (le dataset public FDA est en US).

### 3. Python
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy alerte_pharmacovigilance\.env.example alerte_pharmacovigilance\.env   # édite le projet
```
Gemini : option A Vertex AI (ton compte, facturation requise) ou option B clé Google AI Studio :
voir `.env.example`.

### 4. Construire les tables dans TON projet
```powershell
python scripts\build_tables.py     # drug_alias_manual -> drug_mapping -> faers_flat
python scripts\smoke_test.py metformin    # teste les 7 outils SQL sans LLM
```
`BQ_MAX_BYTES_BILLED` (20 Go par défaut) refuse toute requête trop coûteuse.

### 5. Lancer
```powershell
# terminal 1
python -m mcp_server.server
# terminal 2
adk web
```
Choisis `alerte_pharmacovigilance` dans adk web et pose ta question.

## Questions à essayer
- « Quels effets indésirables augmentent pour la metformine ? »
- « Même question pour Xarelto » (marque -> table de correspondance -> rivaroxaban)
- « Y a-t-il un signal pour l'atorvastatine ? »

## Limites à garder en tête
- FAERS = déclarations spontanées : une hausse n'est pas une incidence et ne prouve pas la causalité.
- Les dernières données disponibles dépendent de la mise à jour du dataset public :
  l'agent utilise la dernière année COMPLÈTE retournée par `donnees_disponibles`.
- Vérifie le schéma de `drug_event` dans la console BigQuery si une requête de `sql/` échoue
  (noms et types de champs).
- Projet pédagogique, pas un dispositif médical.
