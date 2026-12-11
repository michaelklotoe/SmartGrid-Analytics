-- =============================================================================
-- OLAP 2 - Croisement segment de clientèle x tranche horaire (CUBE) - 2025
-- CUBE(a, b) calcule tous les regroupements : (a,b), (a), (b), ().
-- * part_pct : part de la ligne dans son niveau de regroupement (les parts des
--   lignes de détail somment à 100 %, celles des sous-totaux aussi) ;
-- * kwh_moyen : kWh moyen par compteur et par demi-heure = intensité de la
--   consommation, comparable entre tranches de durées différentes ;
-- * indice_intensite : kwh_moyen rapporté à la moyenne du segment (1 = moyenne).
--   La pointe est la tranche où cet indice est le plus élevé.
-- =============================================================================
WITH cube AS (
    SELECT CASE WHEN GROUPING(tc.segment) = 1 THEN 'Tous segments' ELSE tc.segment END AS segment,
           CASE WHEN GROUPING(t.tranche) = 1 THEN 'Toutes tranches' ELSE t.tranche END AS tranche,
           GROUPING(tc.segment) AS g_seg, GROUPING(t.tranche) AS g_tr,
           min(t.ordre_tranche) AS ordre,
           sum(f.kwh) AS kwh, avg(f.kwh) AS kwh_moyen
    FROM dw.fait_consommation f
    JOIN dw.dim_date        d  USING (id_date)
    JOIN dw.dim_temps       t  USING (id_temps)
    JOIN dw.dim_client      cl USING (id_client)
    JOIN dw.dim_type_client tc USING (id_type_client)
    WHERE d.annee = 2025
    GROUP BY CUBE (tc.segment, t.tranche)
)
SELECT segment, tranche,
       round(kwh / 1000, 1)                                                     AS conso_mwh,
       round(100 * kwh / sum(kwh) OVER (PARTITION BY g_seg, g_tr, CASE WHEN g_tr = 0 AND g_seg = 0
                                         THEN segment END), 1)                    AS part_pct,
       round(kwh_moyen, 4)                                                      AS kwh_moyen,
       round(kwh_moyen / max(kwh_moyen) FILTER (WHERE g_tr = 1)
                          OVER (PARTITION BY segment), 2)                       AS indice_intensite
FROM cube
ORDER BY g_seg, segment, g_tr, ordre;
