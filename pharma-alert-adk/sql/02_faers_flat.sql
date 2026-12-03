
-- 1 ligne = 1 (rapport, médicament suspect, effet indésirable)
-- Partitionnement mensuel par date de réception

CREATE OR REPLACE TABLE `@@DS@@.faers_flat`
PARTITION BY DATE_TRUNC(receive_date, MONTH)
CLUSTER BY substance, effet
AS

SELECT
  e.safetyreportid                                        AS report_id,
  SAFE.PARSE_DATE('%Y%m%d', e.receivedate)                AS receive_date,
  e.serious = '1'                                         AS is_serious,
  e.seriousnessdeath = '1'                                AS is_death,
  e.seriousnesshospitalization = '1'                      AS is_hosp,
  SAFE_CAST(e.patient.patientonsetage AS FLOAT64)         AS age,
  e.patient.patientsex                                    AS sex,
  UPPER(TRIM(dr.medicinalproduct))                        AS drug_raw,
  COALESCE(m.substance, UPPER(TRIM(dr.medicinalproduct))) AS substance,
  m.drug_class                                            AS drug_class,
  UPPER(re.reactionmeddrapt)                              AS effet

FROM `@@DS@@.drug_event_raw` e

CROSS JOIN UNNEST(e.patient.drug) dr
CROSS JOIN UNNEST(e.patient.reaction) re

LEFT JOIN `@@DS@@.drug_mapping` m
  ON m.drug_raw = UPPER(TRIM(dr.medicinalproduct))

WHERE dr.drugcharacterization = '1'
  AND re.reactionmeddrapt IS NOT NULL
  AND SAFE.PARSE_DATE('%Y%m%d', e.receivedate)
      BETWEEN DATE '2000-01-01' AND CURRENT_DATE();
