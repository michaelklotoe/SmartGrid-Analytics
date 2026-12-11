-- =============================================================================
-- SmartGrid Analytics - 03 : tables de pilotage de l'ETL
-- =============================================================================
DROP TABLE IF EXISTS etl.controle_qualite, etl.rejets, etl.etl_log CASCADE;

-- Journal des lots : la date du dernier chargement réussi (periode_fin du dernier lot
-- en SUCCES) détermine la fenêtre du prochain chargement incrémental.
CREATE TABLE etl.etl_log (
    id_lot            serial PRIMARY KEY,
    traitement        text NOT NULL DEFAULT 'chargement_dw',
    debut_execution   timestamptz NOT NULL DEFAULT now(),
    fin_execution     timestamptz,
    periode_debut     date,
    periode_fin       date,
    statut            text NOT NULL DEFAULT 'EN_COURS'
                      CHECK (statut IN ('EN_COURS', 'SUCCES', 'ECHEC', 'RIEN_A_CHARGER')),
    lignes_extraites  bigint,
    lignes_chargees   bigint,
    lignes_imputees   bigint,
    lignes_rejetees   bigint,
    incidents_charges int,
    kwh_source        numeric(16,4),
    kwh_cible         numeric(16,4),
    duree_secondes    numeric(10,1),
    message           text
);

-- Résultat de chaque contrôle qualité, par lot
CREATE TABLE etl.controle_qualite (
    id_lot     int REFERENCES etl.etl_log,
    controle   text NOT NULL,
    valeur     numeric,
    seuil      text,
    resultat   text CHECK (resultat IN ('OK', 'ALERTE', 'KO')),
    detail     text
);

-- Valeurs écartées par l'ETL (aberrantes, négatives, doublons) : traçabilité
CREATE TABLE etl.rejets (
    id_lot      int REFERENCES etl.etl_log,
    id_compteur text,
    horodatage  timestamp,
    kwh         numeric(12,4),
    motif       text
);
