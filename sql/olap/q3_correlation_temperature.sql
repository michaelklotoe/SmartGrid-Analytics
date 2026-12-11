-- =============================================================================
-- OLAP 3 - Corrélation entre température et consommation (CORR), par segment
-- Grain retenu : le JOUR (kWh moyen par compteur et température moyenne du jour
-- dans la région), jours ouvrés uniquement. Au grain demi-heure, la corrélation
-- serait faussée par le cycle jour/nuit (il fait plus chaud l'après-midi ET on
-- consomme plus le jour) : on mesurerait le profil horaire, pas l'effet météo.
-- regr_slope donne la pente : kWh supplémentaires par compteur et par °C.
-- =============================================================================
WITH conso_jour AS (
    SELECT tc.segment, f.id_date, z.id_region,
           sum(f.kwh) / count(DISTINCT f.sk_compteur) AS kwh_par_compteur
    FROM dw.fait_consommation f
    JOIN dw.dim_date        d  USING (id_date)
    JOIN dw.dim_zone        z  ON z.id_zone = f.id_zone
    JOIN dw.dim_client      cl USING (id_client)
    JOIN dw.dim_type_client tc USING (id_type_client)
    WHERE d.jour_ouvre
    GROUP BY tc.segment, f.id_date, z.id_region
), meteo_jour AS (
    SELECT id_date, id_region, avg(temperature) AS temperature
    FROM dw.dim_meteo GROUP BY id_date, id_region
)
SELECT c.segment,
       count(*)                                                       AS nb_jours_regions,
       round(corr(m.temperature, c.kwh_par_compteur)::numeric, 3)     AS correlation,
       round(regr_slope(c.kwh_par_compteur, m.temperature)::numeric, 3) AS kwh_par_degre,
       round((100 * regr_slope(c.kwh_par_compteur, m.temperature)
              / avg(c.kwh_par_compteur))::numeric, 1)                 AS pct_par_degre,
       round(regr_r2(c.kwh_par_compteur, m.temperature)::numeric, 3)  AS r2
FROM conso_jour c JOIN meteo_jour m USING (id_date, id_region)
GROUP BY ROLLUP (c.segment)
ORDER BY correlation DESC NULLS LAST;
