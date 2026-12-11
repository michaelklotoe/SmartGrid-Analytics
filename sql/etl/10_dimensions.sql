-- =============================================================================
-- ETL - chargement des dimensions depuis le staging (exécuté à chaque lot)
-- Ordre : dimensions « parents » d'abord (région, type), puis enfants (zone, client).
-- MERGE (PostgreSQL 15+) : insère les nouveaux membres, met à jour les attributs
-- de type 1 (écrasement) des membres existants.
-- =============================================================================

-- Régions ---------------------------------------------------------------------
MERGE INTO dw.dim_region d
USING staging.stg_regions s ON d.code_region = s.code_region
WHEN MATCHED THEN UPDATE SET nom_region = s.nom_region, chef_lieu = s.chef_lieu,
                             latitude = s.latitude, longitude = s.longitude
WHEN NOT MATCHED THEN INSERT (code_region, nom_region, chef_lieu, latitude, longitude)
                      VALUES (s.code_region, s.nom_region, s.chef_lieu, s.latitude, s.longitude);

-- Zones (flocon -> région) ---------------------------------------------------------
MERGE INTO dw.dim_zone d
USING (SELECT s.*, r.id_region FROM staging.stg_zones s
       JOIN dw.dim_region r USING (code_region)) s
ON d.code_zone = s.code_zone
WHEN MATCHED THEN UPDATE SET quartier = s.quartier, commune = s.commune, id_region = s.id_region,
                             latitude = s.latitude, longitude = s.longitude
WHEN NOT MATCHED THEN INSERT (code_zone, quartier, commune, id_region, latitude, longitude)
                      VALUES (s.code_zone, s.quartier, s.commune, s.id_region, s.latitude, s.longitude);

-- Types de client ------------------------------------------------------------------
MERGE INTO dw.dim_type_client d
USING staging.stg_types_client s ON d.code_segment = s.code_segment
WHEN MATCHED THEN UPDATE SET segment = s.segment
WHEN NOT MATCHED THEN INSERT (code_segment, segment) VALUES (s.code_segment, s.segment);

-- Clients (flocon -> type de client, SCD type 1) ------------------------------------
MERGE INTO dw.dim_client d
USING (SELECT s.*, t.id_type_client, z.id_zone FROM staging.stg_clients s
       JOIN dw.dim_type_client t USING (code_segment)
       JOIN dw.dim_zone z USING (code_zone)) s
ON d.code_client = s.code_client
WHEN MATCHED THEN UPDATE SET nom_client = s.nom_client, id_type_client = s.id_type_client,
                             id_zone = s.id_zone, puissance_souscrite_kva = s.puissance_souscrite_kva,
                             telephone = s.telephone
WHEN NOT MATCHED THEN INSERT (code_client, nom_client, id_type_client, id_zone,
                              puissance_souscrite_kva, telephone, date_creation)
                      VALUES (s.code_client, s.nom_client, s.id_type_client, s.id_zone,
                              s.puissance_souscrite_kva, s.telephone, s.date_creation);

-- Météo : uniquement les relevés pas encore présents ----------------------------------
INSERT INTO dw.dim_meteo (id_region, id_date, heure, temperature, humidite, precipitations_mm, categorie)
SELECT r.id_region, to_char(s.date, 'YYYYMMDD')::int, s.heure, s.temperature, s.humidite,
       s.precipitations_mm, s.categorie
FROM staging.stg_meteo s JOIN dw.dim_region r USING (code_region)
ON CONFLICT (id_region, id_date, heure) DO NOTHING;
