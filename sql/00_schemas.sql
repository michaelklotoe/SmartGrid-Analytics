-- =============================================================================
-- SmartGrid Analytics - 00 : schémas de l'architecture décisionnelle
-- =============================================================================
-- staging       : couche 2, copie brute des données extraites (avant transformation)
-- dw            : couche 3, entrepôt historisé modélisé en flocon
-- dm_commercial : couche 4, magasin de données « Commercial » (vues matérialisées)
-- dm_technique  : couche 4, magasin de données « Technique » (vues matérialisées)
-- etl           : pilotage de l'ETL (journal des lots, contrôles qualité, rejets)
-- =============================================================================
CREATE SCHEMA IF NOT EXISTS staging;
CREATE SCHEMA IF NOT EXISTS dw;
CREATE SCHEMA IF NOT EXISTS dm_commercial;
CREATE SCHEMA IF NOT EXISTS dm_technique;
CREATE SCHEMA IF NOT EXISTS etl;

COMMENT ON SCHEMA staging IS 'Zone de préparation : copie brute des sources, rechargée à chaque lot';
COMMENT ON SCHEMA dw IS 'Entrepôt de données (modèle en flocon), historisé';
COMMENT ON SCHEMA dm_commercial IS 'Datamart Commercial : consommation, chiffre d''affaires, segments';
COMMENT ON SCHEMA dm_technique IS 'Datamart Technique : qualité de service, pertes, anomalies';
COMMENT ON SCHEMA etl IS 'Pilotage ETL : etl_log, contrôles qualité, rejets';
