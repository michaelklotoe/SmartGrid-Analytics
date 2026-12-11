-- =============================================================================
-- OLAP 5 - Détection d'anomalies : compteurs dont la consommation hebdomadaire
-- chute de plus de 70 % par rapport à leur moyenne glissante sur 4 semaines.
-- Améliorations par rapport au squelette du sujet :
--   * semaine identifiée par id_semaine (année ISO x 100 + semaine) : les données
--     couvrent deux années, le numéro de semaine seul se répéterait ;
--   * semaines complètes uniquement (336 demi-heures) : une semaine partielle
--     (pose du compteur, fin de période) serait une fausse chute ;
--   * on exige 4 semaines de référence (pas de moyenne sur 1 ou 2 semaines).
-- =============================================================================
WITH hebdo AS (
    SELECT c.id_compteur, d.id_semaine, min(d.date) AS debut_semaine,
           SUM(f.kwh) AS kwh_sem, count(*) AS nb_demi_heures
    FROM dw.fait_consommation f
    JOIN dw.dim_date d USING (id_date)
    JOIN dw.dim_compteur c USING (sk_compteur)
    GROUP BY c.id_compteur, d.id_semaine
), glissant AS (
    SELECT *,
           AVG(kwh_sem) OVER w   AS moy_4s,
           COUNT(*)     OVER w   AS nb_ref
    FROM hebdo
    WHERE nb_demi_heures = 336
    WINDOW w AS (PARTITION BY id_compteur ORDER BY id_semaine
                 ROWS BETWEEN 4 PRECEDING AND 1 PRECEDING)
)
SELECT id_compteur, debut_semaine, round(kwh_sem, 1) AS kwh_semaine,
       round(moy_4s, 1) AS moyenne_4_semaines,
       round(100 * (1 - kwh_sem / moy_4s), 1) AS chute_pct
FROM glissant
WHERE nb_ref = 4 AND kwh_sem < 0.3 * moy_4s
ORDER BY id_compteur, debut_semaine;
