-- =============================================================================
-- OLAP 4 - Les 5 zones les plus touchées par les coupures, par région (2025)
-- Critère principal : minutes x clients coupés (contribution au SAIDI), qui
-- combine fréquence, durée et nombre de clients touchés. RANK() OVER (PARTITION
-- BY région) recommence le classement à 1 dans chaque région.
-- =============================================================================
WITH clients_zone AS (
    SELECT id_zone, count(*) AS nb_clients FROM dw.dim_client GROUP BY id_zone
), coupures_zone AS (
    SELECT r.nom_region AS region, z.quartier AS zone, cz.nb_clients,
           count(*) AS nb_coupures,
           sum(i.duree_minutes) AS minutes_coupure,
           round(avg(i.duree_minutes)) AS duree_moyenne_min,
           sum(i.duree_minutes * i.nb_clients_impactes) AS minutes_clients
    FROM dw.fait_incidents i
    JOIN dw.dim_date   d USING (id_date)
    JOIN dw.dim_zone   z USING (id_zone)
    JOIN dw.dim_region r USING (id_region)
    JOIN clients_zone cz USING (id_zone)
    WHERE d.annee = 2025
    GROUP BY r.nom_region, z.quartier, cz.nb_clients
), classement AS (
    SELECT *, round(minutes_clients::numeric / nb_clients / 60, 1) AS saidi_zone_heures,
           RANK() OVER (PARTITION BY region ORDER BY minutes_clients DESC) AS rang
    FROM coupures_zone
)
SELECT region, rang, zone, nb_coupures, duree_moyenne_min, saidi_zone_heures, minutes_clients
FROM classement
WHERE rang <= 5
ORDER BY region, rang;
