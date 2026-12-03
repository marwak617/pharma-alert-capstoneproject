# Rapport de projet : Système multi-agents d'alerte en pharmacovigilance

**Google ADK · Gemini · MCP · BigQuery · Terraform**

| | |
|---|---|
| Auteur | Marwa Kharbichi |
| Date | 03/12/2026 |
| Contexte | Data Maroc Bootcamp |
| Dépôt |  | _"https://github.com/marwak617/pharma-alert-capstoneproject"_

---

## Table des matières

1. [Contexte et objectifs du projet](#1-contexte-et-objectifs-du-projet)
2. [Architecture](#2-architecture)
3. [Données et modélisation](#3-données-et-modélisation)
4. [Contexte métier et questions métier](#4-contexte-métier-et-questions-métier)
5. [Collaboration entre agents : débat et vote](#5-collaboration-entre-agents--débat-et-vote)
6. [Exécution du projet (preuves)](#6-exécution-du-projet-preuves)
7. [Résultats de l'exécution des agents](#7-résultats-de-lexécution-des-agents)
8. [Limites et perspectives](#8-limites-et-perspectives)
9. [Annexes](#9-annexes)

---

## 1. Contexte et objectifs du projet

### 1.1 Point de départ

Ce projet met en place un système multi-agents qui répond à des questions métier du domaine médical, posées en langage naturel. Les réponses ne sont pas inventées par le modèle : elles s'appuient sur des requêtes SQL exécutées dans BigQuery, sur de vraies données.

Le fonctionnement est le suivant : un utilisateur pose sa question, des agents interrogent la base de données, un comité d'experts débat puis vote sur les résultats, et enfin une note d'alerte est rédigée puis contrôlée avant d'être remise à l'utilisateur.

### 1.2 Cas d'usage retenu : la pharmacovigilance

La pharmacovigilance surveille les effets indésirables des médicaments après leur mise sur le marché. La question type devient :

> « Quels effets indésirables augmentent pour la metformine ? »

### 1.3 Objectifs

- Produire une  architecture technique complète : **Google ADK + Gemini + serveur MCP + BigQuery**.
- Répondre à des questions métier par des **requêtes SQL** exécutées dans BigQuery.
- Ajouter une **table de correspondance** pour normaliser les noms de médicaments (marques, noms commerciaux, variantes).
- Ajouter un **mécanisme de collaboration entre agents** (débat puis vote) pour fiabiliser le diagnostic.
- Déployer l'infrastructure sur **mon propre compte Google Cloud**, avec Terraform.

### 1.4 Technologies

| Couche | Outil | Rôle |
|---|---|---|
| Orchestration d'agents | Google ADK | `SequentialAgent`, `ParallelAgent`, agent personnalisé de vote |
| Modèle de langage | Gemini | Raisonnement, rédaction, contrôle qualité |
| Accès aux données | MCP (Streamable HTTP, port 8001) | Expose les requêtes SQL comme outils aux agents |
| Entrepôt de données | BigQuery | Stockage et requêtes SQL |
| Infrastructure | Terraform | APIs, dataset BigQuery, compte de service |
| Interface | `adk web` | Chat de test des agents |
| Source de données | FDA FAERS via openFDA | Rapports d'effets indésirables |

---

## 2. Architecture

### 2.1 Vue d'ensemble

```
👩‍⚕️ « Quels effets indésirables augmentent pour la metformine ? »
   │
   ▼
💬 Interface de chat (adk web)
   │
   ▼
🤖 SequentialAgent « alerte_pharmacovigilance » (Google ADK + Gemini)
   │
   ├── 🔎 1. Enquêteur ──── outils via MCP ─────┐
   │         écrit {analyse}                    ▼
   │                            🔌 Serveur MCP (Streamable HTTP, port 8001)
   │                               ├── donnees_disponibles    → QUELLE PÉRIODE ?
   │                               ├── resoudre_medicament    → TABLE DE CORRESPONDANCE
   │                               ├── trouver_hausses        → QUOI augmente ?
   │                               ├── evaluer_risque         → QUELLE GRAVITÉ ?
   │                               ├── comparer_au_marche     → MÉDICAMENT, CLASSE OU MARCHÉ ?
   │                               ├── detail_effet           → DEPUIS QUAND ?
   │                               └── exemples_rapports      → DANS QUEL CONTEXTE ?
   │                                         │
   │                                         ▼
   │                            🗄️ BigQuery (faers_flat, drug_mapping)
   │
   ├── 🧑‍⚖️ 2. Comité, tour 1 (ParallelAgent)
   │         pharmacologue · épidémiologiste · clinicien → avis indépendants
   │
   ├── 💬 3. Comité, tour 2 (DÉBAT)
   │         chacun lit les avis des deux autres, conteste, peut changer d'avis
   │
   ├── 🗳️ 4. VoteAgent (code Python, sans LLM)
   │         vote pondéré par la confiance → {decision}
   │
   ├── ✍️ 5. Rédacteur (aucun outil) : lit {analyse} + {decision}, écrit {note}
   │
   └── ✅ 6. Vérificateur (aucun outil) : compare {note} à {analyse} et au vote,
             corrige et liste ses corrections (contrôle qualité)
```



### 2.2 Chaîne de données

```
openFDA (fichiers JSON zippés)
        │  scripts/load_drug_event.py
        ▼
BigQuery : drug_event_raw          (rapports FAERS, schéma réduit)
        │  sql/01_drug_mapping.sql   (+ data/alias_manuels.csv)
        ▼
BigQuery : drug_mapping            (nom brut → substance + classe)
        │  sql/02_faers_flat.sql
        ▼
BigQuery : faers_flat              (1 ligne = 1 rapport × 1 médicament suspect × 1 effet)
        │
        ▼
Serveur MCP (7 outils SQL)  →  Agents ADK
```

### 2.3 Infrastructure (Terraform)

Terraform provisionne, dans mon projet Google Cloud :

- les APIs : BigQuery, Vertex AI, IAM, Service Usage ;
- le dataset BigQuery `pharmacovigilance` (localisation **US**) ;
- un compte de service `pharmaco-agent` avec les rôles minimaux (`bigquery.jobUser`, `aiplatform.user`, lecture sur le dataset).

L'authentification passe par mon compte Google (`gcloud auth application-default login`) : aucune clé JSON n'est stockée.

### 2.4 Rôle de chaque agent

| Agent | Outils | Entrée | Sortie |
|---|---|---|---|
| Enquêteur | 7 outils MCP | Question de l'utilisateur | `{analyse}` : dossier factuel chiffré |
| Pharmacologue (tour 1 et 2) | aucun | `{analyse}` | avis : plausibilité pharmacologique |
| Épidémiologiste (tour 1 et 2) | aucun | `{analyse}` | avis : solidité statistique, biais |
| Clinicien (tour 1 et 2) | aucun | `{analyse}` | avis : gravité, sécurité patient |
| VoteAgent | aucun (code Python) | avis du tour 2 | `{decision}` : verdict, consensus, escalade |
| Rédacteur | aucun | `{analyse}`, `{decision}` | `{note}` : note d'alerte |
| Vérificateur | aucun | `{note}`, `{analyse}`, `{decision}` | note finale + liste des corrections |

---

## 3. Données et modélisation

### 3.1 Source

Les données proviennent du **FDA Adverse Event Reporting System (FAERS)**, diffusé par openFDA sous forme de fichiers JSON zippés. Elles ont été chargées dans ma table BigQuery `drug_event_raw` avec un schéma réduit aux champs utiles.

- Période chargée : 2024 à 2026
- Volume chargé : presque 3 905 855 rapports pour 2024–2026

>  l'Explorateur BigQuery montrant les tables `drug_event_raw`, `drug_alias_manual`, `drug_mapping`, `faers_flat`
>
> ![Tables BigQuery](images/15_bigquery_tables.png)

### 3.2 Table `faers_flat`

Table aplatie, **partitionnée par `receive_date`** et **clusterisée par `substance, effet`** pour limiter le coût des requêtes.

| Colonne | Description |
|---|---|
| `report_id` | Identifiant du rapport |
| `receive_date` | Date de réception du rapport |
| `is_serious` | Rapport grave (booléen) |
| `is_death` | Décès (booléen) |
| `is_hosp` | Hospitalisation (booléen) |
| `age`, `sex` | Âge du patient, sexe (1 = homme, 2 = femme) |
| `drug_raw` | Nom du médicament tel que déclaré |
| `substance` | Substance normalisée (via la table de correspondance) |
| `drug_class` | Classe pharmacologique |
| `effet` | Effet indésirable (terme MedDRA) |

Seuls les médicaments déclarés **suspects** (`drugcharacterization = '1'`) sont conservés.

### 3.3 Table de correspondance `drug_mapping`

Les déclarants écrivent le même médicament de multiples façons (marque, nom commercial, faute). La table de correspondance convertit chaque **nom brut** en **substance normalisée + classe pharmacologique**.

- **Automatique** : pour chaque nom brut, on retient la substance (`generic_name`) et la classe (`pharm_class_epc`) les plus fréquentes dans l'annotation openFDA. Les sels sont retirés (METFORMIN HYDROCHLORIDE devient METFORMIN) pour regrouper les variantes.
- **Manuelle** : `data/alias_manuels.csv` complète la table (ex. GLUCOPHAGE → METFORMIN, XARELTO → RIVAROXABAN). Les alias manuels priment sur l'automatique.

---

## 4. Contexte métier et questions métier

### 4.1 La pharmacovigilance

Un **signal** est une hausse de déclarations d'un effet indésirable pour un médicament. Le métier doit décider rapidement si ce signal est :

- **réel et préoccupant** (SIGNAL_CONFIRME),
- **à surveiller** (A_SURVEILLER),
- ou un **faux positif** (FAUX_POSITIF).



### 4.2 Les cinq questions métier

| N° | Question | Outil MCP |
|---|---|---|
| Q1 | **QUOI** augmente ? | `trouver_hausses` |
| Q2 | **QUELLE GRAVITÉ** ? | `evaluer_risque` |
| Q3 | **MÉDICAMENT, CLASSE OU MARCHÉ** ? | `comparer_au_marche` |
| Q4 | **DEPUIS QUAND** ? | `detail_effet` |
| Q5 | **DANS QUEL CONTEXTE** ? | `exemples_rapports` |

Une question préalable **Q0** retrouve le nom exact de la substance grâce à la table de correspondance (outil `resoudre_medicament`).

### 4.3 En-tête commun des requêtes

Chaque requête ci-dessous est exécutée dans la console BigQuery, précédée de cet en-tête qui fixe la substance, l'effet analysé et les périodes comparées (année en cours depuis janvier contre la même période de l'année précédente).

```sql
DECLARE v_substance STRING DEFAULT 'METFORMIN';
DECLARE v_effet     STRING DEFAULT 'DIARRHOEA';   -- à remplacer par un effet issu de la Q1
DECLARE fin_cur     DATE DEFAULT (SELECT MAX(receive_date) FROM `mobileappproject-479713.pharmacovigilance.faers_flat`);
DECLARE debut_cur   DATE DEFAULT DATE_TRUNC(fin_cur, YEAR);
DECLARE debut_prec  DATE DEFAULT DATE_SUB(debut_cur, INTERVAL 1 YEAR);
DECLARE fin_prec    DATE DEFAULT DATE_SUB(fin_cur, INTERVAL 1 YEAR);
DECLARE v_classe    STRING DEFAULT (
  SELECT drug_class FROM `mobileappproject-479713.pharmacovigilance.drug_mapping`
  WHERE substance = v_substance AND drug_class IS NOT NULL
  GROUP BY drug_class ORDER BY COUNT(*) DESC LIMIT 1);
```

---

### Q0. Retrouver la substance (table de correspondance)

**Objectif :** convertir un nom saisi par l'utilisateur en substance normalisée, avec la classe et le volume de rapports.

```sql
SELECT substance, ANY_VALUE(drug_class) AS classe,
       COUNT(DISTINCT report_id) AS n_rapports,
       ARRAY_AGG(DISTINCT drug_raw LIMIT 5) AS noms_vus
FROM `mobileappproject-479713.pharmacovigilance.faers_flat`
WHERE substance LIKE '%METFORMIN%' OR drug_raw LIKE '%METFORMIN%'
GROUP BY substance ORDER BY n_rapports DESC LIMIT 10;
```



---

### Q1. QUOI augmente ?

**Objectif :** lister les effets indésirables dont les déclarations augmentent entre la période précédente et la période courante, avec un seuil minimal de 30 rapports pour éviter le bruit.

```sql
SELECT *, SAFE_DIVIDE(n_cur - n_prec, n_prec) AS variation, n_prec = 0 AS nouveau
FROM (
  SELECT effet,
    COUNT(DISTINCT IF(receive_date BETWEEN debut_cur  AND fin_cur,  report_id, NULL)) AS n_cur,
    COUNT(DISTINCT IF(receive_date BETWEEN debut_prec AND fin_prec, report_id, NULL)) AS n_prec
  FROM `mobileappproject-479713.pharmacovigilance.faers_flat`
  WHERE substance = v_substance
    AND (receive_date BETWEEN debut_cur AND fin_cur OR receive_date BETWEEN debut_prec AND fin_prec)
  GROUP BY effet)
WHERE n_cur >= 30
ORDER BY COALESCE(SAFE_DIVIDE(n_cur - n_prec, n_prec), 999) DESC
LIMIT 10;
```


> Résultat de la requête Q1
>
> ![Q1 - résultat](images/q1_resultat.png)



---

### Q2. QUELLE GRAVITÉ ?

**Objectif :** mesurer, pour l'effet retenu, le taux de cas graves, de décès et d'hospitalisations, l'âge médian et un score de risque (`n_rapports × (taux_grave + taux_deces)`).

```sql
WITH r AS (
  SELECT report_id, LOGICAL_OR(is_serious) AS s, LOGICAL_OR(is_death) AS d,
         LOGICAL_OR(is_hosp) AS h, ANY_VALUE(age) AS age
  FROM `mobileappproject-479713.pharmacovigilance.faers_flat`
  WHERE substance = v_substance AND effet = UPPER(v_effet)
    AND receive_date BETWEEN debut_cur AND fin_cur
  GROUP BY report_id)
SELECT COUNT(*) AS n_rapports,
       AVG(IF(s, 1, 0)) AS taux_grave,
       AVG(IF(d, 1, 0)) AS taux_deces,
       AVG(IF(h, 1, 0)) AS taux_hospitalisation,
       APPROX_QUANTILES(age, 2)[OFFSET(1)] AS age_median,
       COUNT(*) * (AVG(IF(s, 1, 0)) + AVG(IF(d, 1, 0))) AS score_risque
FROM r;
```



> Résultat de la requête Q2
>
> ![Q2 - résultat](images/q2_resultat.png)



---

### Q3. MÉDICAMENT, CLASSE OU MARCHÉ ?

**Objectif :** déterminer si la hausse est **propre au médicament**, partagée par **sa classe pharmacologique**, ou **générale** à tout le marché. On compare le taux de l'effet (part des rapports qui mentionnent l'effet) entre les deux périodes, pour chaque périmètre.

```sql
WITH base AS (
  SELECT report_id, substance, drug_class, effet,
         CASE WHEN receive_date BETWEEN debut_cur  AND fin_cur  THEN 'courante'
              WHEN receive_date BETWEEN debut_prec AND fin_prec THEN 'precedente' END AS periode
  FROM `mobileappproject-479713.pharmacovigilance.faers_flat`
  WHERE receive_date BETWEEN debut_prec AND fin_cur),
sc AS (
  SELECT 'medicament' AS portee, periode, report_id, effet FROM base WHERE substance = v_substance AND periode IS NOT NULL
  UNION ALL SELECT 'classe', periode, report_id, effet FROM base WHERE drug_class = v_classe AND periode IS NOT NULL
  UNION ALL SELECT 'marche', periode, report_id, effet FROM base WHERE periode IS NOT NULL)
SELECT portee, periode,
       COUNT(DISTINCT report_id) AS rapports_total,
       COUNT(DISTINCT IF(effet = UPPER(v_effet), report_id, NULL)) AS rapports_effet,
       SAFE_DIVIDE(COUNT(DISTINCT IF(effet = UPPER(v_effet), report_id, NULL)),
                   COUNT(DISTINCT report_id)) AS taux_effet
FROM sc GROUP BY portee, periode ORDER BY portee, periode;
```



> Résultat de la requête Q3
>
> ![Q3 - résultat](images/q3_resultat.png)

**Interprétation :** si le taux monte pour le médicament mais pas pour la classe ni pour le marché, la hausse est propre au médicament

---

### Q4. DEPUIS QUAND ?

**Objectif :** reconstituer la série mensuelle des déclarations (total et cas graves) pour situer le début de la hausse.

```sql
SELECT FORMAT_DATE('%Y-%m', receive_date) AS mois,
       COUNT(DISTINCT report_id) AS n,
       COUNT(DISTINCT IF(is_serious, report_id, NULL)) AS n_graves
FROM `mobileappproject-479713.pharmacovigilance.faers_flat`
WHERE substance = v_substance AND effet = UPPER(v_effet)
  AND receive_date >= debut_prec
GROUP BY mois ORDER BY mois;
```



> Résultat de la requête Q4 (tableau ou graphique)
>
> ![Q4 - résultat](images/q4_resultat.png)



---

### Q5. DANS QUEL CONTEXTE ?

**Objectif :** examiner des exemples de rapports graves (âge, sexe, décès, hospitalisation, autres médicaments suspects) pour comprendre le contexte clinique.

```sql
WITH ids AS (
  SELECT DISTINCT report_id
  FROM `mobileappproject-479713.pharmacovigilance.faers_flat`
  WHERE substance = v_substance AND effet = UPPER(v_effet) AND is_serious
    AND receive_date BETWEEN debut_cur AND fin_cur
  LIMIT 10)
SELECT f.report_id, ANY_VALUE(f.receive_date) AS date_reception,
       ANY_VALUE(f.age) AS age, ANY_VALUE(f.sex) AS sexe,
       LOGICAL_OR(f.is_death) AS deces, LOGICAL_OR(f.is_hosp) AS hospitalisation,
       STRING_AGG(DISTINCT f.substance) AS medicaments_suspects
FROM `mobileappproject-479713.pharmacovigilance.faers_flat` f
JOIN ids USING (report_id)
WHERE f.receive_date BETWEEN debut_cur AND fin_cur
GROUP BY f.report_id;
```



> Résultat de la requête Q5
>
> ![Q5 - résultat](images/q5_resultat.png)



---

### 4.5 Synthèse des réponses

| Question | Constat principal |
|---|---|
| Q1 – QUOI | Les résultats montrent une augmentation importante de plusieurs effets indésirables associés à la metformine par rapport à la période précédente. Les hausses les plus marquées concernent la rétinite (44 rapports contre 4), le lupus vulgaire (54 contre 5), l'œdème pulmonaire (31 contre 4) et la présyncope (36 contre 5). Ces augmentations constituent des signaux à surveiller en pharmacovigilance, notamment pour identifier les effets nécessitant une investigation plus approfondie. |
| Q2 – GRAVITÉ |Sur les 41 rapports analysés concernant l'augmentation de la vitesse de sédimentation des globules rouges, 100 % sont considérés comme graves et hospitalisés, tandis que 95,1 % sont associés à un décès. L'âge médian des patients est de 43 ans. Le score de risque obtenu est de 80, ce qui indique un niveau de gravité particulièrement élevé dans les rapports étudiés. |
| Q3 – MÉDICAMENT / CLASSE / MARCHÉ | Les résultats montrent que la proportion de rapports associés à l'effet étudié (diarrhée) diminue pour la metformine, passant d'environ 10,4 % à 8,8 %. Pour sa classe thérapeutique, cette proportion reste stable autour de 16,5 %, tandis qu'au niveau du marché, elle connaît une légère augmentation, passant d'environ 3,22 % à 3,25 %. Cela suggère que le signal ne concerne pas uniquement la metformine et mérite d'être étudié à l'échelle de sa classe et du marché. |
| Q4 – DEPUIS QUAND | L'évolution mensuelle des rapports liés à la diarrhée montre que le phénomène est présent tout au long de la période étudiée, de janvier à août 2025. Le mois de juillet présente le nombre le plus élevé de déclarations, avec 101 rapports, dont 87 graves. Cette évolution montre une fluctuation du nombre de signalements, avec une concentration particulièrement importante en juillet.|
| Q5 – CONTEXTE |L'analyse des exemples de rapports graves montre des situations concernant aussi bien des femmes que des hommes. Parmi les trois cas présentés, deux concernent des femmes et un concerne un homme. Les rapports comportent des situations d'hospitalisation et de décès, ce qui souligne l'importance d'examiner les caractéristiques des patients et les médicaments suspectés afin de mieux comprendre le contexte de survenue des effets indésirables.|

---

## 5. Collaboration entre agents : débat et vote

Pour éviter qu'un seul agent tranche seul, un **comité de trois experts** examine le dossier de l'Enquêteur.

| Expert | Angle d'analyse |
|---|---|
| Pharmacologue | Plausibilité pharmacologique : mécanisme, effets déjà connus de la classe, interactions |
| Épidémiologiste / biostatisticien | Solidité statistique, comparaison médicament / classe / marché, biais de notification |
| Clinicien (sécurité patient) | Gravité, décès, hospitalisations, populations touchées |

### 5.1 Déroulement

1. **Tour 1 (indépendant, en parallèle)** : chaque expert rend un avis (verdict, confiance de 1 à 5, argument clé, question aux collègues) sans connaître les autres.
2. **Tour 2 (débat)** : chaque expert lit les avis des deux autres, conteste les arguments faibles, reconnaît les solides, puis maintient ou change son verdict.
3. **Vote (code Python, sans LLM)** : décision traçable et reproductible.

### 5.2 Règles du vote

- Chaque vote est **pondéré par la confiance** de l'expert (1 à 5).
- **Majorité** : un verdict l'emporte s'il recueille plus de 50 % du poids total.
- **Égalité ou désaccord** (« divisé ») : verdict `A_SURVEILLER` avec **escalade humaine**.
- **Veto de précaution** : si le résultat est `FAUX_POSITIF` mais que le clinicien vote `SIGNAL_CONFIRME` avec une confiance d'au moins 4, le verdict devient `A_SURVEILLER` avec escalade.
- La décision conserve l'historique : votes des deux tours, experts ayant changé d'avis, opinions minoritaires.

### 5.3 Pourquoi un vote en code plutôt qu'un agent ?

Le calcul du verdict final est déterministe : on peut l'auditer, le tester et il ne dépend pas de l'humeur du modèle. Le Rédacteur et le Vérificateur reçoivent ce résultat et **n'ont pas le droit de le modifier**.



---

## 6. Exécution du projet (preuves)



### 6.1 Connexion à mon compte Google

```powershell
gcloud auth login
gcloud auth application-default login
gcloud config set project TON_PROJECT_ID
gcloud auth application-default set-quota-project TON_PROJECT_ID
```


### 6.2 Infrastructure avec Terraform

```powershell
cd terraform
copy terraform.tfvars.example terraform.tfvars
terraform init
terraform apply
cd ..
```

> `terraform apply` terminé (`Apply complete!` et sorties `dataset`, `service_account`)
>
> ![terraform apply](images/02_terraform_apply_2.png)

### 6.3 Environnement Python

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```


### 6.4 Configuration

```powershell
copy alerte_pharmacovigilance\.env.example alerte_pharmacovigilance\.env
```


### 6.5 Chargement des données FAERS

```powershell
python scripts/load_drug_event.py --depuis-annee 2024
```

> fin du chargement (`Terminé : ... drug_event_raw = ... rapports`)
>
> ![Chargement](images/05_load_drug_event_2.png)

### 6.6 Construction des tables

```powershell
python scripts\build_tables.py
```

> 📸 **Capture à insérer** : exécution de `build_tables.py` (Go facturés et nombre de lignes de `drug_mapping` et `faers_flat`)
>
> ![build_tables](images/06_build_tables_2.png)

### 6.7 Test des outils SQL

```powershell
python scripts\smoke_test.py metformin
```

> sortie du test dans le fichier txt : resultat_test_metformin


### 6.8 Lancement du serveur MCP

```powershell
python -m mcp_server.server
```

> Serveur MCP en écoute sur le port 8001
>
> ![Serveur MCP](images/08_mcp_server_2.png)

### 6.9 Lancement de l'interface

```powershell
adk web
```

> `adk web` démarré et agent `alerte_pharmacovigilance` sélectionné
>
> ![adk web](images/09_adk_web_agent_2.png)

---

## 7. Résultats de l'exécution des agents

**Question posée dans `adk web` :** _« Quels effets indésirables augmentent pour la metformine ? »_

### 7.1 Enquêteur : appels aux outils MCP

> la trace des appels d'outils (`donnees_disponibles`, `resoudre_medicament`, `trouver_hausses`, …)
>
> ![Enquêteur](images/10_agent_enqueteur.png)

### 7.2 Comité, tour 1 : avis indépendants

> Avis des trois experts
> Avis du pharmaco
> ![pharmaco tour 1](images/avis_pharmaco.png)

> Avis du clinicien
> ![clinicien tour 1](images/avis_clinicien.png)

> Avis du epidemio
>![epidemio tour 1](images/r1_epidemio.png)

### 7.3 Comité, tour 2 : débat

> Avis révisés des trois experts
> Avis du pharmaco round 2
> ![Pharmaco tour 2](images/r2_pharmaco.png)

> Avis du epidemio round 2
> ![epidemio tour 2](images/r2_epidemio.png)

> Avis du clinicien round 2
> ![clinicien tour 2](images/r2_clinicien.png)

### 7.4 Vote

> message « 🗳️ Vote du comité » (verdict, consensus, règle appliquée)
>
> ![Vote](images/verdict_final.png)

### 7.5 Note d'alerte finale et corrections du Vérificateur

>  NOTE FINALE et liste des CORRECTIONS
>
> ![Note finale](images/résultat.png)

> Note final corrigée
> ![Note finale](images/note_final_corrigée.png)



## 8. Limites et perspectives

### 8.1 Limites

- **Déclarations spontanées** : FAERS recense des signalements, pas des incidences. Une hausse de déclarations ne prouve pas une causalité et peut venir de la médiatisation d'un médicament ou d'une campagne de notification.
- **Données incomplètes sur l'année en cours** : l'analyse compare l'année en cours depuis janvier à la même période de l'année précédente.
- **Qualité des noms de médicaments** : la table de correspondance automatique repose sur l'annotation openFDA, absente de certains rapports ; les alias manuels comblent une partie des manques.
- **Projet pédagogique** : ce système n'est pas un dispositif médical et ne remplace pas une évaluation de pharmacovigilance.

### 8.2 Perspectives

- Ajouter une mesure de **disproportionnalité** (PRR, ROR) pour comparer rigoureusement un médicament à son marché.
- Enrichir les alias avec des **noms commerciaux locaux** (ex. marché marocain).
- Automatiser la surveillance : exécution périodique avec alerte lorsque le vote renvoie `SIGNAL_CONFIRME`.
- Déployer le serveur MCP et les agents sur **Cloud Run** avec le compte de service créé par Terraform.
- Ajouter d'autres cas métier sur la même architecture (dispositifs médicaux, ruptures de stock, réadmissions).

---

## 9. Annexes

### 9.1 Structure du projet

```
pharma-alert-adk/
├── README.md
├── requirements.txt
├── terraform/                    # APIs, dataset BigQuery, compte de service
├── data/alias_manuels.csv        # alias manuels de la table de correspondance
├── sql/
│   ├── 01_drug_mapping.sql       # table de correspondance
│   └── 02_faers_flat.sql         # table aplatie
├── scripts/
│   ├── load_drug_event.py        # chargement openFDA → BigQuery
│   ├── build_tables.py           # construction des tables
│   └── smoke_test.py             # test des 7 outils SQL
├── mcp_server/
│   ├── queries.py                # requêtes SQL (logique métier)
│   └── server.py                 # serveur MCP (port 8001)
└── alerte_pharmacovigilance/
    ├── .env.example
    └── agent.py                  # agents ADK, comité, vote
```





### 9.2 Références

- openFDA – Drug Adverse Event API : <https://open.fda.gov/apis/drug/event/>
- openFDA – Téléchargements : <https://open.fda.gov/apis/downloads>
- Google Agent Development Kit (ADK), Model Context Protocol (MCP), documentation BigQuery et Terraform (provider `google`).
