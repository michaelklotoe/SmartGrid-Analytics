-- =============================================================================
-- Tableau des 8 KPI de l'année 2025 (N) comparés à 2024 (N-1), avec objectif,
-- seuils d'alerte et statut (VERT / ORANGE / ROUGE). Les fiches détaillées sont
-- dans docs/fiches_kpi.md.
-- =============================================================================
WITH c AS (
    SELECT annee,
           sum(kwh) / 1000                                              AS conso_mwh,
           100 * sum(kwh_hc) / sum(kwh)                                 AS part_hc,
           (sum(kwh_pointe) / sum(nb_demi_heures_pointe)) / (sum(kwh) / sum(nb_demi_heures)) AS facteur_pointe,
           sum(ca_estime_fcfa) / 1e6                                    AS ca_mfcfa
    FROM dm_commercial.mv_conso_mensuelle GROUP BY annee
), q AS (
    SELECT annee,
           sum(minutes_clients_coupes) / 60.0 / (SELECT count(*) FROM dw.dim_client) AS saidi_h,
           sum(clients_impactes)::numeric / (SELECT count(*) FROM dw.dim_client)     AS saifi
    FROM dm_technique.mv_qualite_service_zone GROUP BY annee
), s AS (
    SELECT 100.0 * count(*) FILTER (WHERE anomalie_en_cours)
           / (SELECT count(*) FROM dw.dim_compteur WHERE est_courant) AS taux_suspects
    FROM dm_technique.mv_compteurs_suspects
), n AS (SELECT * FROM c JOIN q USING (annee) WHERE annee = 2025),
   p AS (SELECT * FROM c JOIN q USING (annee) WHERE annee = 2024),
kpi AS (
    SELECT 1 AS ordre, 'Consommation totale' AS kpi, 'MWh' AS unite, n.conso_mwh AS valeur_2025, p.conso_mwh AS valeur_2024,
           p.conso_mwh * 1.06 AS objectif, 'écart à la prévision (N-1 +6 %) : vert ≤ 3 %, orange ≤ 6 %' AS seuils,
           CASE WHEN abs(n.conso_mwh / (p.conso_mwh * 1.06) - 1) <= 0.03 THEN 'VERT'
                WHEN abs(n.conso_mwh / (p.conso_mwh * 1.06) - 1) <= 0.06 THEN 'ORANGE' ELSE 'ROUGE' END AS statut
    FROM n, p
    UNION ALL
    SELECT 2, 'Variation N / N-1', '%', 100 * (n.conso_mwh / p.conso_mwh - 1), NULL, 6,
           'vert 3 à 10 % ; orange 0-3 % ou 10-15 % ; rouge < 0 ou > 15 %',
           CASE WHEN 100 * (n.conso_mwh / p.conso_mwh - 1) BETWEEN 3 AND 10 THEN 'VERT'
                WHEN 100 * (n.conso_mwh / p.conso_mwh - 1) BETWEEN 0 AND 15 THEN 'ORANGE' ELSE 'ROUGE' END
    FROM n, p
    UNION ALL
    SELECT 3, 'Facteur de pointe', 'ratio', n.facteur_pointe, p.facteur_pointe, 1.2,
           'vert ≤ 1,2 ; orange ≤ 1,4 ; rouge > 1,4',
           CASE WHEN n.facteur_pointe <= 1.2 THEN 'VERT' WHEN n.facteur_pointe <= 1.4 THEN 'ORANGE' ELSE 'ROUGE' END
    FROM n, p
    UNION ALL
    SELECT 4, 'Part heures creuses', '%', n.part_hc, p.part_hc, 25,
           'vert ≥ 25 % ; orange 20-25 % ; rouge < 20 %',
           CASE WHEN n.part_hc >= 25 THEN 'VERT' WHEN n.part_hc >= 20 THEN 'ORANGE' ELSE 'ROUGE' END
    FROM n, p
    UNION ALL
    SELECT 5, 'SAIDI', 'h / client / an', n.saidi_h, p.saidi_h, 12,
           'vert ≤ 12 h ; orange ≤ 20 h ; rouge > 20 h',
           CASE WHEN n.saidi_h <= 12 THEN 'VERT' WHEN n.saidi_h <= 20 THEN 'ORANGE' ELSE 'ROUGE' END
    FROM n, p
    UNION ALL
    SELECT 6, 'SAIFI', 'coupures / client / an', n.saifi, p.saifi, 10,
           'vert ≤ 10 ; orange ≤ 15 ; rouge > 15',
           CASE WHEN n.saifi <= 10 THEN 'VERT' WHEN n.saifi <= 15 THEN 'ORANGE' ELSE 'ROUGE' END
    FROM n, p
    UNION ALL
    SELECT 7, 'Taux de compteurs suspects', '%', s.taux_suspects, NULL, 2,
           'vert < 2 % ; orange ≤ 5 % ; rouge > 5 %',
           CASE WHEN s.taux_suspects < 2 THEN 'VERT' WHEN s.taux_suspects <= 5 THEN 'ORANGE' ELSE 'ROUGE' END
    FROM s
    UNION ALL
    SELECT 8, 'Chiffre d''affaires estimé', 'M FCFA', n.ca_mfcfa, p.ca_mfcfa, p.ca_mfcfa * 1.08,
           'objectif N-1 +8 % : vert ≥ 100 % ; orange ≥ 95 % ; rouge < 95 %',
           CASE WHEN n.ca_mfcfa >= p.ca_mfcfa * 1.08 THEN 'VERT'
                WHEN n.ca_mfcfa >= p.ca_mfcfa * 1.08 * 0.95 THEN 'ORANGE' ELSE 'ROUGE' END
    FROM n, p
)
SELECT kpi, unite, round(valeur_2025::numeric, 2) AS valeur_2025, round(valeur_2024::numeric, 2) AS valeur_2024,
       round(objectif::numeric, 2) AS objectif, statut, seuils
FROM kpi ORDER BY ordre;
