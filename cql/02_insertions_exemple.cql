-- =============================================================================
-- Exemples d'insertion (le chargement en masse est fait par cassandra_store.py,
-- avec des requêtes préparées et des lots mono-partition exécutés en parallèle)
-- =============================================================================
USE smartgrid;

-- Q1 : trois mesures d'un compteur (une insertion = un « upsert » : réinsérer la même
-- clé primaire écrase la valeur, il n'y a jamais de doublon)
INSERT INTO mesures_par_compteur_jour (id_compteur, jour, horodatage, kwh, tension)
VALUES ('CPT-DEMO', '2025-12-31', '2025-12-31 19:00:00+0000', 0.412, 228.4);
INSERT INTO mesures_par_compteur_jour (id_compteur, jour, horodatage, kwh, tension)
VALUES ('CPT-DEMO', '2025-12-31', '2025-12-31 19:30:00+0000', 0.455, 226.1);
INSERT INTO mesures_par_compteur_jour (id_compteur, jour, horodatage, kwh, tension)
VALUES ('CPT-DEMO', '2025-12-31', '2025-12-31 20:00:00+0000', 0.471, 225.0);

-- Lot mono-partition : atomique et efficace (même clé de partition)
BEGIN UNLOGGED BATCH
  INSERT INTO mesures_par_compteur_jour (id_compteur, jour, horodatage, kwh, tension)
  VALUES ('CPT-DEMO', '2025-12-31', '2025-12-31 20:30:00+0000', 0.468, 225.3);
  INSERT INTO mesures_par_compteur_jour (id_compteur, jour, horodatage, kwh, tension)
  VALUES ('CPT-DEMO', '2025-12-31', '2025-12-31 21:00:00+0000', 0.402, 227.9);
APPLY BATCH;

-- Q2
INSERT INTO compteurs_par_zone (code_zone, type_client, id_compteur, code_client, nom_client,
                                modele, statut, quartier, commune)
VALUES ('LIT-DEMO', 'Commerce', 'CPT-DEMO', 'CL-DEMO', 'Boutique Démo', 'Hexing HXE310',
        'actif', 'Akpakpa', 'Cotonou');

-- Q3
INSERT INTO coupures_par_region_jour (code_region, jour, heure_debut, id_coupure, heure_fin,
                                      code_zone, quartier, duree_minutes, nb_clients_impactes, cause)
VALUES ('LIT', '2025-12-31', '2025-12-31 18:42:00+0000', 'CP-DEMO', '2025-12-31 19:37:00+0000',
        'LIT-DEMO', 'Akpakpa', 55, 12, 'Surcharge transformateur');

-- Q4
INSERT INTO conso_journaliere_par_client (code_client, mois, jour, kwh_total, kwh_hp, kwh_hc, nb_mesures)
VALUES ('CL-DEMO', '2025-12', '2025-12-31', 31.2, 26.0, 5.2, 48);

-- Donnée temporaire : TTL en secondes (ici 1 heure), supprimée automatiquement
INSERT INTO mesures_par_compteur_jour (id_compteur, jour, horodatage, kwh, tension)
VALUES ('CPT-DEMO', '2025-12-31', '2025-12-31 23:30:00+0000', 0.120, 230.0) USING TTL 3600;

-- Nettoyage des lignes de démonstration
DELETE FROM mesures_par_compteur_jour WHERE id_compteur = 'CPT-DEMO' AND jour = '2025-12-31';
DELETE FROM compteurs_par_zone WHERE code_zone = 'LIT-DEMO';
DELETE FROM coupures_par_region_jour WHERE code_region = 'LIT' AND jour = '2025-12-31'
  AND heure_debut = '2025-12-31 18:42:00+0000' AND id_coupure = 'CP-DEMO';
DELETE FROM conso_journaliere_par_client WHERE code_client = 'CL-DEMO' AND mois = '2025-12';
