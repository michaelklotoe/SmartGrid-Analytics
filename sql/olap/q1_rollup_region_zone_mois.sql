-- =============================================================================
-- OLAP 1 - Consommation par région, zone et mois, avec sous-totaux et total
--          général (ROLLUP). Année 2025. Version « entrepôt » (table de faits).
-- ROLLUP(a, b, c) calcule les regroupements (a,b,c), (a,b), (a) et () :
-- détail mensuel, sous-total par zone, sous-total par région, total général.
-- GROUPING(col) = 1 quand la colonne est « agrégée » sur la ligne de sous-total.
-- =============================================================================
SELECT CASE WHEN GROUPING(r.nom_region) = 1 THEN 'TOTAL GÉNÉRAL' ELSE r.nom_region END AS region,
       CASE WHEN GROUPING(z.quartier) = 1 AND GROUPING(r.nom_region) = 0
            THEN '-- sous-total région --' ELSE z.quartier END                          AS zone,
       CASE WHEN GROUPING(d.annee_mois) = 1 AND GROUPING(z.quartier) = 0
            THEN '-- sous-total zone --' ELSE d.annee_mois END                          AS mois,
       round(sum(f.kwh) / 1000, 2)                                                     AS conso_mwh,
       GROUPING(r.nom_region, z.quartier, d.annee_mois)                                AS niveau
FROM dw.fait_consommation f
JOIN dw.dim_date   d USING (id_date)
JOIN dw.dim_zone   z ON z.id_zone = f.id_zone
JOIN dw.dim_region r USING (id_region)
WHERE d.annee = 2025
GROUP BY ROLLUP (r.nom_region, z.quartier, d.annee_mois)
ORDER BY r.nom_region NULLS LAST, z.quartier NULLS LAST, d.annee_mois NULLS LAST;
