-- =============================================================================
-- ETL - dimensions à évolution lente de type 2 : Compteur (statut) et Tarif (prix)
-- Principe : on ne modifie jamais une version passée ; un changement « ferme » la
-- version courante (date_fin, est_courant = false) et ouvre une nouvelle version.
-- Les faits déjà chargés gardent la clé de substitution de la version en vigueur
-- au moment de la mesure : l'historique n'est pas réécrit.
-- =============================================================================

-- ---------------------------------------------------------------------------
-- 1. Dim_Compteur
-- ---------------------------------------------------------------------------
-- 1a. Attributs de type 1 (modèle) : écrasés sur toutes les versions
UPDATE dw.dim_compteur d SET modele = s.modele
FROM staging.stg_compteurs s
WHERE d.id_compteur = s.id_compteur AND d.modele <> s.modele;

-- 1b. Nouveaux compteurs. Si le statut a déjà changé avant le premier chargement,
--     on reconstitue deux versions : « actif » depuis la pose, puis le statut actuel.
INSERT INTO dw.dim_compteur (id_compteur, modele, date_pose, statut, date_debut, date_fin, est_courant)
SELECT s.id_compteur, s.modele, s.date_pose, 'actif', s.date_pose, s.date_statut - 1, false
FROM staging.stg_compteurs s
WHERE s.statut <> 'actif' AND s.date_statut > s.date_pose
  AND NOT EXISTS (SELECT 1 FROM dw.dim_compteur d WHERE d.id_compteur = s.id_compteur);

INSERT INTO dw.dim_compteur (id_compteur, modele, date_pose, statut, date_debut, date_fin, est_courant)
SELECT s.id_compteur, s.modele, s.date_pose, s.statut,
       CASE WHEN s.statut <> 'actif' AND s.date_statut > s.date_pose THEN s.date_statut
            ELSE s.date_pose END,
       '9999-12-31', true
FROM staging.stg_compteurs s
WHERE NOT EXISTS (SELECT 1 FROM dw.dim_compteur d WHERE d.id_compteur = s.id_compteur AND d.est_courant);

-- 1c. Changement de statut : fermeture de la version courante ...
DROP TABLE IF EXISTS chg_statut;
CREATE TEMP TABLE chg_statut AS
SELECT s.* FROM staging.stg_compteurs s
JOIN dw.dim_compteur d ON d.id_compteur = s.id_compteur AND d.est_courant
WHERE d.statut <> s.statut;

UPDATE dw.dim_compteur d
SET date_fin = c.date_statut - 1, est_courant = false
FROM chg_statut c
WHERE d.id_compteur = c.id_compteur AND d.est_courant;

-- ... et ouverture de la nouvelle version
INSERT INTO dw.dim_compteur (id_compteur, modele, date_pose, statut, date_debut, date_fin, est_courant)
SELECT id_compteur, modele, date_pose, statut, date_statut, '9999-12-31', true FROM chg_statut;

-- ---------------------------------------------------------------------------
-- 2. Dim_Tarif : chaque (code_tarif, date_effet) est une version
-- ---------------------------------------------------------------------------
INSERT INTO dw.dim_tarif (code_tarif, libelle, code_segment, prix_kwh_hp, prix_kwh_hc,
                          date_effet, date_debut, date_fin, est_courant)
SELECT s.code_tarif, s.libelle, s.code_segment, s.prix_kwh_hp, s.prix_kwh_hc,
       s.date_effet, s.date_effet, '9999-12-31', false
FROM staging.stg_tarifs s
WHERE NOT EXISTS (SELECT 1 FROM dw.dim_tarif t
                  WHERE t.code_tarif = s.code_tarif AND t.date_debut = s.date_effet);

-- Recalcul des bornes de validité : une version se termine la veille de la suivante.
-- En deux temps (fermer puis ouvrir) pour respecter l'index « une seule version courante ».
DROP TABLE IF EXISTS bornes_tarif;
CREATE TEMP TABLE bornes_tarif AS
SELECT sk_tarif,
       COALESCE(lead(date_debut) OVER (PARTITION BY code_tarif ORDER BY date_debut) - 1,
                date '9999-12-31') AS fin
FROM dw.dim_tarif;

UPDATE dw.dim_tarif t SET date_fin = b.fin, est_courant = false
FROM bornes_tarif b
WHERE t.sk_tarif = b.sk_tarif AND b.fin <> '9999-12-31' AND (t.date_fin <> b.fin OR t.est_courant);

UPDATE dw.dim_tarif t SET date_fin = b.fin, est_courant = true
FROM bornes_tarif b
WHERE t.sk_tarif = b.sk_tarif AND b.fin = '9999-12-31' AND NOT t.est_courant;
