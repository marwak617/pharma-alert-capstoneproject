-- TABLE DE CORRESPONDANCE : nom brut déclaré -> substance normalisée + classe pharmacologique
-- Règle : alias manuels (data/alias_manuels.csv) > correspondance automatique openFDA
CREATE OR REPLACE TABLE `@@DS@@.drug_mapping` AS
WITH ranked AS (
  SELECT raw, generic_name, drug_class,
         ROW_NUMBER() OVER (PARTITION BY raw ORDER BY n DESC) AS rk
  FROM (
    SELECT
      UPPER(TRIM(dr.medicinalproduct))                 AS raw,
      UPPER(dr.openfda.generic_name[SAFE_OFFSET(0)])   AS generic_name,
      dr.openfda.pharm_class_epc[SAFE_OFFSET(0)]       AS drug_class,
      COUNT(*)                                         AS n
    FROM `@@DS@@.drug_event_raw` e, UNNEST(e.patient.drug) dr
    WHERE dr.medicinalproduct IS NOT NULL
      AND dr.openfda.generic_name[SAFE_OFFSET(0)] IS NOT NULL
    GROUP BY raw, generic_name, drug_class
  )
),
auto AS (
  SELECT
    raw AS drug_raw,
    -- retire les sels (HYDROCHLORIDE, SODIUM...) pour regrouper METFORMIN / METFORMIN HYDROCHLORIDE
    TRIM(REGEXP_REPLACE(generic_name,
      r'(\s+(HYDROCHLORIDE|HCL|SODIUM|POTASSIUM|CALCIUM|SULFATE|SULPHATE|MALEATE|TARTRATE|SUCCINATE|MESYLATE|BESYLATE|ACETATE|PHOSPHATE|CITRATE|BROMIDE|HYDROBROMIDE|FUMARATE|BISULFATE|MONOHYDRATE|DIHYDRATE|ANHYDROUS))+$',
      '')) AS substance,
    drug_class,
    'auto' AS source
  FROM ranked
  WHERE rk = 1
)
SELECT drug_raw, substance, drug_class, source
FROM auto
WHERE drug_raw NOT IN (SELECT UPPER(alias) FROM `@@DS@@.drug_alias_manual`)
UNION ALL
SELECT UPPER(alias), UPPER(substance), NULLIF(classe, ''), 'manuel'
FROM `@@DS@@.drug_alias_manual`;
