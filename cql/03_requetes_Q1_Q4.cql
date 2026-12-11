-- =============================================================================
-- Requêtes Q1 à Q4 : chacune fournit la clé de partition complète => lecture
-- d'une seule partition, sur un seul nœud, sans ALLOW FILTERING.
-- =============================================================================
USE smartgrid;

-- Q1 : courbe de charge du compteur CPT-00001 le 15 mars 2025
SELECT horodatage, kwh, tension
FROM mesures_par_compteur_jour
WHERE id_compteur = 'CPT-00001' AND jour = '2025-03-15';

-- Q1 bis : tranche horaire (range sur la clé de clustering) : la pointe du soir
SELECT horodatage, kwh FROM mesures_par_compteur_jour
WHERE id_compteur = 'CPT-00001' AND jour = '2025-03-15'
  AND horodatage >= '2025-03-15 18:00:00+0000' AND horodatage < '2025-03-15 22:00:00+0000';

-- Q2 : compteurs de la zone et leur type de client
SELECT id_compteur, type_client, nom_client, statut
FROM compteurs_par_zone WHERE code_zone = 'LIT-AKP00';

-- Q2 bis : uniquement les commerces de la zone (filtre sur la 1re colonne de clustering)
SELECT id_compteur, nom_client FROM compteurs_par_zone
WHERE code_zone = 'LIT-AKP00' AND type_client = 'Commerce';

-- Q3 : coupures du 12 juin 2025 dans le Littoral, triées par heure
SELECT heure_debut, quartier, duree_minutes, nb_clients_impactes, cause
FROM coupures_par_region_jour WHERE code_region = 'LIT' AND jour = '2025-06-12';

-- Q4 : consommation journalière du client CL000001 en mars 2025
SELECT jour, kwh_total, kwh_hp, kwh_hc
FROM conso_journaliere_par_client WHERE code_client = 'CL000001' AND mois = '2025-03';

-- Contre-exemple (refusé par Cassandra) : sans clé de partition, il faudrait lire
-- tout le cluster. Cassandra renvoie une erreur et exige ALLOW FILTERING.
-- SELECT * FROM mesures_par_compteur_jour WHERE kwh > 5;
