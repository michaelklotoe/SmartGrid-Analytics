-- =============================================================================
-- SmartGrid Analytics - 02 : entrepôt de données (schéma dw, modèle en flocon)
-- =============================================================================
--   Fait_Consommation (snapshot périodique, grain = 1 compteur x 1 demi-heure)
--   Fait_Incidents    (transactionnel,      grain = 1 coupure)
--   Dimensions : Date, Temps, Compteur (SCD2), Client -> TypeClient,
--                Zone -> Région, Tarif (SCD2), Météo -> Région
-- =============================================================================
DROP TABLE IF EXISTS dw.fait_consommation, dw.fait_incidents, dw.dim_meteo, dw.dim_tarif,
    dw.dim_compteur, dw.dim_client, dw.dim_type_client, dw.dim_zone, dw.dim_region,
    dw.dim_temps, dw.dim_date CASCADE;

-- -----------------------------------------------------------------------------
-- Dim_Date : une ligne par jour, clé « intelligente » AAAAMMJJ
-- (lisible, triable, et utilisable directement comme clé de partitionnement)
-- -----------------------------------------------------------------------------
CREATE TABLE dw.dim_date (
    id_date        int PRIMARY KEY,               -- ex. 20250315
    date           date NOT NULL UNIQUE,
    jour           smallint NOT NULL,             -- 1..31
    jour_semaine   smallint NOT NULL,             -- 1 = lundi ... 7 = dimanche (ISO)
    nom_jour       text NOT NULL,
    semaine        smallint NOT NULL,             -- semaine ISO 1..53
    annee_iso      smallint NOT NULL,
    id_semaine     int NOT NULL,                  -- annee_iso*100 + semaine (ex. 202511)
    debut_semaine  date NOT NULL,
    mois           smallint NOT NULL,
    nom_mois       text NOT NULL,
    annee_mois     text NOT NULL,                 -- '2025-03'
    trimestre      smallint NOT NULL,
    libelle_trimestre text NOT NULL,              -- 'T1 2025'
    annee          smallint NOT NULL,
    jour_ouvre     boolean NOT NULL,
    jour_ferie     boolean NOT NULL,
    libelle_ferie  text,
    saison         text NOT NULL                  -- saisons climatiques du sud Bénin
);

-- Génération par script (le calendrier ne vient d'aucune source) ; les jours fériés
-- sont lus dans staging.stg_jours_feries. Idempotent : peut être relancée.
CREATE OR REPLACE FUNCTION dw.generer_dim_date(p_debut date, p_fin date) RETURNS int
LANGUAGE sql AS $$
    WITH jours AS (SELECT d::date AS d FROM generate_series(p_debut, p_fin, interval '1 day') d)
    INSERT INTO dw.dim_date
    SELECT to_char(j.d, 'YYYYMMDD')::int, j.d, extract(day FROM j.d), extract(isodow FROM j.d),
           (ARRAY['Lundi','Mardi','Mercredi','Jeudi','Vendredi','Samedi','Dimanche'])
               [extract(isodow FROM j.d)],
           extract(week FROM j.d), extract(isoyear FROM j.d),
           extract(isoyear FROM j.d) * 100 + extract(week FROM j.d),
           date_trunc('week', j.d)::date, extract(month FROM j.d),
           (ARRAY['Janvier','Février','Mars','Avril','Mai','Juin','Juillet','Août','Septembre',
                  'Octobre','Novembre','Décembre'])[extract(month FROM j.d)],
           to_char(j.d, 'YYYY-MM'), extract(quarter FROM j.d),
           'T' || extract(quarter FROM j.d) || ' ' || extract(year FROM j.d),
           extract(year FROM j.d),
           extract(isodow FROM j.d) <= 5 AND f.date IS NULL,
           f.date IS NOT NULL, f.libelle,
           CASE WHEN extract(month FROM j.d) IN (12, 1, 2, 3) THEN 'Grande saison sèche'
                WHEN extract(month FROM j.d) BETWEEN 4 AND 7 THEN 'Grande saison des pluies'
                WHEN extract(month FROM j.d) = 8 THEN 'Petite saison sèche'
                ELSE 'Petite saison des pluies' END
    FROM jours j LEFT JOIN staging.stg_jours_feries f ON f.date = j.d
    ON CONFLICT (id_date) DO UPDATE
        SET jour_ouvre = EXCLUDED.jour_ouvre, jour_ferie = EXCLUDED.jour_ferie,
            libelle_ferie = EXCLUDED.libelle_ferie
    RETURNING 1
$$;

-- -----------------------------------------------------------------------------
-- Dim_Temps : 48 demi-heures, tranches horaires et période tarifaire
-- -----------------------------------------------------------------------------
CREATE TABLE dw.dim_temps (
    id_temps         smallint PRIMARY KEY,         -- 0 = 00:00, 47 = 23:30
    heure_debut      time NOT NULL,
    heure_fin        time NOT NULL,
    heure            smallint NOT NULL,
    minute           smallint NOT NULL,
    libelle          text NOT NULL,                 -- '19:30-20:00'
    tranche          text NOT NULL,                 -- Nuit / Matin / Journée / Pointe du soir
    ordre_tranche    smallint NOT NULL,
    est_heure_pleine boolean NOT NULL,              -- HC = 22h00-06h00
    periode_tarifaire text NOT NULL                 -- 'HP' / 'HC'
);
INSERT INTO dw.dim_temps
SELECT i, t, t + interval '30 minutes', extract(hour FROM t), extract(minute FROM t),
       to_char(t, 'HH24:MI') || '-' || to_char(t + interval '30 minutes', 'HH24:MI'),
       CASE WHEN h >= 22 OR h < 6 THEN 'Nuit' WHEN h < 9 THEN 'Matin'
            WHEN h < 18 THEN 'Journée' ELSE 'Pointe du soir' END,
       CASE WHEN h >= 22 OR h < 6 THEN 1 WHEN h < 9 THEN 2 WHEN h < 18 THEN 3 ELSE 4 END,
       NOT (h >= 22 OR h < 6),
       CASE WHEN h >= 22 OR h < 6 THEN 'HC' ELSE 'HP' END
FROM (SELECT i, (time '00:00' + i * interval '30 minutes') AS t, i / 2 AS h
      FROM generate_series(0, 47) i) s;

-- -----------------------------------------------------------------------------
-- Hiérarchie géographique (flocon) : Dim_Zone -> Dim_Region
-- -----------------------------------------------------------------------------
CREATE TABLE dw.dim_region (
    id_region   serial PRIMARY KEY,
    code_region text NOT NULL UNIQUE,
    nom_region  text NOT NULL,                     -- département
    chef_lieu   text NOT NULL,
    latitude    numeric(8,4),
    longitude   numeric(8,4)
);
CREATE TABLE dw.dim_zone (
    id_zone     serial PRIMARY KEY,
    code_zone   text NOT NULL UNIQUE,
    quartier    text NOT NULL,
    commune     text NOT NULL,
    id_region   int NOT NULL REFERENCES dw.dim_region,
    latitude    numeric(8,4),
    longitude   numeric(8,4)
);

-- -----------------------------------------------------------------------------
-- Clientèle (flocon) : Dim_Client -> Dim_TypeClient
-- -----------------------------------------------------------------------------
CREATE TABLE dw.dim_type_client (
    id_type_client serial PRIMARY KEY,
    code_segment   text NOT NULL UNIQUE,
    segment        text NOT NULL                     -- Ménage, Commerce, Industrie, Administration
);
CREATE TABLE dw.dim_client (
    id_client       serial PRIMARY KEY,
    code_client     text NOT NULL UNIQUE,            -- clé naturelle
    nom_client      text NOT NULL,
    id_type_client  int NOT NULL REFERENCES dw.dim_type_client,
    id_zone         int NOT NULL REFERENCES dw.dim_zone,   -- adresse de raccordement
    puissance_souscrite_kva int,
    telephone       text,
    date_creation   date
);

-- -----------------------------------------------------------------------------
-- Dim_Compteur : SCD type 2 sur le statut
-- -----------------------------------------------------------------------------
CREATE TABLE dw.dim_compteur (
    sk_compteur  serial PRIMARY KEY,                 -- clé de substitution (une par version)
    id_compteur  text NOT NULL,                      -- clé naturelle (métier)
    modele       text NOT NULL,                      -- SCD type 1 (écrasé)
    date_pose    date NOT NULL,
    statut       text NOT NULL,                      -- SCD type 2 (historisé)
    date_debut   date NOT NULL,
    date_fin     date NOT NULL DEFAULT '9999-12-31',
    est_courant  boolean NOT NULL DEFAULT true,
    UNIQUE (id_compteur, date_debut),
    CHECK (date_fin >= date_debut)
);
-- une seule version courante par compteur
CREATE UNIQUE INDEX ux_compteur_courant ON dw.dim_compteur (id_compteur) WHERE est_courant;

-- -----------------------------------------------------------------------------
-- Dim_Tarif : SCD type 2 (un changement de prix crée une nouvelle version)
-- -----------------------------------------------------------------------------
CREATE TABLE dw.dim_tarif (
    sk_tarif     serial PRIMARY KEY,
    code_tarif   text NOT NULL,
    libelle      text NOT NULL,
    code_segment text NOT NULL,
    prix_kwh_hp  numeric(10,2) NOT NULL,             -- FCFA / kWh heures pleines
    prix_kwh_hc  numeric(10,2) NOT NULL,             -- FCFA / kWh heures creuses
    date_effet   date NOT NULL,
    date_debut   date NOT NULL,
    date_fin     date NOT NULL DEFAULT '9999-12-31',
    est_courant  boolean NOT NULL DEFAULT true,
    UNIQUE (code_tarif, date_debut)
);
CREATE UNIQUE INDEX ux_tarif_courant ON dw.dim_tarif (code_tarif) WHERE est_courant;

-- -----------------------------------------------------------------------------
-- Dim_Météo : relevé horaire par région, rattaché aux faits par (région, date, heure)
-- -----------------------------------------------------------------------------
CREATE TABLE dw.dim_meteo (
    id_meteo          serial PRIMARY KEY,
    id_region         int NOT NULL REFERENCES dw.dim_region,
    id_date           int NOT NULL REFERENCES dw.dim_date,
    heure             smallint NOT NULL CHECK (heure BETWEEN 0 AND 23),
    temperature       numeric(4,1),
    humidite          smallint,
    precipitations_mm numeric(6,1),
    categorie         text,
    UNIQUE (id_region, id_date, heure)
);

-- -----------------------------------------------------------------------------
-- Fait_Consommation : snapshot périodique, partitionné par mois (RANGE sur id_date)
-- -----------------------------------------------------------------------------
CREATE TABLE dw.fait_consommation (
    id_date          int      NOT NULL REFERENCES dw.dim_date,
    id_temps         smallint NOT NULL REFERENCES dw.dim_temps,
    sk_compteur      int      NOT NULL REFERENCES dw.dim_compteur,
    id_client        int      NOT NULL REFERENCES dw.dim_client,
    id_zone          int      NOT NULL REFERENCES dw.dim_zone,
    sk_tarif         int      NOT NULL REFERENCES dw.dim_tarif,
    id_meteo         int               REFERENCES dw.dim_meteo,
    kwh              numeric(12,4) NOT NULL CHECK (kwh >= 0),
    montant_estime   numeric(14,2) NOT NULL,          -- FCFA
    est_heure_pleine boolean  NOT NULL,
    est_impute       boolean  NOT NULL DEFAULT false, -- valeur reconstituée par l'ETL
    id_lot           int      NOT NULL,
    PRIMARY KEY (id_date, id_temps, sk_compteur)      -- doit contenir la clé de partition
) PARTITION BY RANGE (id_date);

-- Crée les partitions mensuelles manquantes entre deux dates (appelée par l'ETL)
CREATE OR REPLACE FUNCTION dw.creer_partitions_mois(p_debut date, p_fin date) RETURNS int
LANGUAGE plpgsql AS $$
DECLARE m date; n int := 0; nom text;
BEGIN
    FOR m IN SELECT generate_series(date_trunc('month', p_debut), p_fin, interval '1 month')::date LOOP
        nom := 'fait_consommation_' || to_char(m, 'YYYY_MM');
        IF to_regclass('dw.' || nom) IS NULL THEN
            EXECUTE format('CREATE TABLE dw.%I PARTITION OF dw.fait_consommation
                            FOR VALUES FROM (%s) TO (%s)', nom,
                           to_char(m, 'YYYYMMDD'), to_char(m + interval '1 month', 'YYYYMMDD'));
            n := n + 1;
        END IF;
    END LOOP;
    RETURN n;
END $$;

-- Index secondaires (créés sur la table mère, donc hérités par chaque partition)
CREATE INDEX ix_conso_compteur_date ON dw.fait_consommation (sk_compteur, id_date);
CREATE INDEX ix_conso_zone_date ON dw.fait_consommation (id_zone, id_date);

-- -----------------------------------------------------------------------------
-- Fait_Incidents : fait transactionnel, une ligne par coupure
-- -----------------------------------------------------------------------------
CREATE TABLE dw.fait_incidents (
    id_incident         serial PRIMARY KEY,
    code_coupure        text NOT NULL UNIQUE,         -- clé naturelle (dégénérée)
    id_date             int NOT NULL REFERENCES dw.dim_date,
    id_temps            smallint NOT NULL REFERENCES dw.dim_temps,   -- demi-heure de début
    id_zone             int NOT NULL REFERENCES dw.dim_zone,
    horodatage_debut    timestamp NOT NULL,
    horodatage_fin      timestamp NOT NULL,
    duree_minutes       int NOT NULL CHECK (duree_minutes > 0),
    nb_clients_impactes int NOT NULL CHECK (nb_clients_impactes >= 0),
    cause               text,
    id_lot              int NOT NULL
);
CREATE INDEX ix_incidents_zone_date ON dw.fait_incidents (id_zone, id_date);
CREATE INDEX ix_incidents_date ON dw.fait_incidents (id_date);

COMMENT ON TABLE dw.fait_consommation IS 'Snapshot périodique : 1 ligne = consommation d''un compteur sur une demi-heure';
COMMENT ON TABLE dw.fait_incidents IS 'Fait transactionnel : 1 ligne = 1 coupure';
COMMENT ON TABLE dw.dim_compteur IS 'SCD type 2 sur le statut (date_debut, date_fin, est_courant)';
COMMENT ON TABLE dw.dim_tarif IS 'SCD type 2 : chaque révision de prix crée une version';
