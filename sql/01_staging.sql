-- =============================================================================
-- SmartGrid Analytics - 01 : zone de préparation (staging)
-- =============================================================================
-- Tables UNLOGGED : pas d'écriture dans le journal WAL, chargement plus rapide.
-- Acceptable ici car le staging est entièrement reconstruit à chaque lot ETL.
-- Les colonnes sont typées « au plus près » de la source, sans contrainte métier :
-- le contrôle et le nettoyage se font pendant la transformation.
-- =============================================================================
DROP TABLE IF EXISTS staging.stg_mesures, staging.stg_regions, staging.stg_zones,
    staging.stg_types_client, staging.stg_clients, staging.stg_compteurs, staging.stg_tarifs,
    staging.stg_meteo, staging.stg_jours_feries, staging.stg_coupures CASCADE;

CREATE UNLOGGED TABLE staging.stg_mesures (
    id_compteur  text,
    horodatage   timestamp,
    kwh          numeric(12,4),
    tension      real,
    source       text,          -- 'archive_csv' ou 'cassandra'
    id_lot       int
);

CREATE UNLOGGED TABLE staging.stg_regions (
    code_region text, nom_region text, chef_lieu text, latitude numeric(8,4), longitude numeric(8,4)
);
CREATE UNLOGGED TABLE staging.stg_zones (
    code_zone text, quartier text, commune text, code_region text,
    latitude numeric(8,4), longitude numeric(8,4)
);
CREATE UNLOGGED TABLE staging.stg_types_client (code_segment text, segment text);
CREATE UNLOGGED TABLE staging.stg_clients (
    code_client text, nom_client text, code_segment text, code_zone text,
    puissance_souscrite_kva int, telephone text, date_creation date
);
CREATE UNLOGGED TABLE staging.stg_compteurs (
    id_compteur text, code_client text, modele text, date_pose date, code_zone text,
    code_tarif text, statut text, date_statut date
);
CREATE UNLOGGED TABLE staging.stg_tarifs (
    code_tarif text, libelle text, code_segment text, prix_kwh_hp numeric(10,2),
    prix_kwh_hc numeric(10,2), date_effet date
);
CREATE UNLOGGED TABLE staging.stg_meteo (
    code_region text, date date, heure smallint, temperature numeric(4,1), humidite smallint,
    precipitations_mm numeric(6,1), categorie text
);
CREATE UNLOGGED TABLE staging.stg_jours_feries (date date, libelle text);
CREATE UNLOGGED TABLE staging.stg_coupures (
    id_coupure text, debut timestamp, fin timestamp, code_zone text, duree_minutes int,
    nb_clients_impactes int, cause text, source text
);
