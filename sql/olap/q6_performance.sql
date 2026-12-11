-- =============================================================================
-- OLAP 6 - Mesure des gains de performance (exécutée par le notebook)
-- Le script Python lance chaque requête plusieurs fois avec EXPLAIN ANALYZE et
-- retient la médiane des temps d'exécution :
--   A. requête 1 (ROLLUP) sur la table de faits         -> q1_rollup_region_zone_mois.sql
--   B. requête 1 (ROLLUP) sur la vue matérialisée       -> q1_rollup_vue_materialisee.sql
--   C. élagage de partitions : un seul mois interrogé (seule la partition du mois est lue)
--   D. courbe de charge d'un compteur sur un jour, avec et sans index
-- =============================================================================

-- C. Élagage de partitions (partition pruning) : le plan ne parcourt que
--    dw.fait_consommation_2025_03
EXPLAIN (ANALYZE, BUFFERS)
SELECT sum(kwh) FROM dw.fait_consommation WHERE id_date BETWEEN 20250301 AND 20250331;

-- D. Courbe de charge (drill-through du tableau de bord opérationnel) : l'index
--    (sk_compteur, id_date) évite de parcourir les ~730 000 lignes du mois
EXPLAIN (ANALYZE, BUFFERS)
SELECT t.libelle, f.kwh
FROM dw.fait_consommation f JOIN dw.dim_temps t USING (id_temps)
JOIN dw.dim_compteur c USING (sk_compteur)
WHERE c.id_compteur = 'CPT-00001' AND f.id_date = 20250315
ORDER BY f.id_temps;
