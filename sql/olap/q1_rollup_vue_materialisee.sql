-- =============================================================================
-- OLAP 1 (bis) - Même requête, servie par la vue matérialisée du datamart
-- commercial (agrégat mensuel précalculé) : résultat identique, beaucoup plus rapide.
-- =============================================================================
SELECT CASE WHEN GROUPING(region) = 1 THEN 'TOTAL GÉNÉRAL' ELSE region END AS region,
       CASE WHEN GROUPING(zone) = 1 AND GROUPING(region) = 0
            THEN '-- sous-total région --' ELSE zone END                   AS zone,
       CASE WHEN GROUPING(annee_mois) = 1 AND GROUPING(zone) = 0
            THEN '-- sous-total zone --' ELSE annee_mois END               AS mois,
       round(sum(kwh) / 1000, 2)                                          AS conso_mwh,
       GROUPING(region, zone, annee_mois)                                 AS niveau
FROM dm_commercial.mv_conso_mensuelle
WHERE annee = 2025
GROUP BY ROLLUP (region, zone, annee_mois)
ORDER BY region NULLS LAST, zone NULLS LAST, annee_mois NULLS LAST;
