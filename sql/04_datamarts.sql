-- =============================================================================
-- SmartGrid Analytics - 04 : magasins de données (datamarts) et modèle sémantique
-- =============================================================================
-- Vues matérialisées = agrégats précalculés, rafraîchis à la fin de chaque lot ETL.
-- Les tableaux de bord Metabase interrogent ces vues (quelques milliers de lignes)
-- au lieu des ~17 millions de lignes de la table de faits.
-- =============================================================================
DROP SCHEMA IF EXISTS dm_commercial CASCADE;
DROP SCHEMA IF EXISTS dm_technique CASCADE;
CREATE SCHEMA dm_commercial;
CREATE SCHEMA dm_technique;

-- -----------------------------------------------------------------------------
-- Vue « sémantique » de base : faits + libellés de toutes les dimensions
-- (équivalent SQL du modèle sémantique Power BI : relations déjà résolues)
-- -----------------------------------------------------------------------------
CREATE VIEW dm_commercial.v_consommation AS
SELECT f.id_date, d.date, d.annee, d.mois, d.annee_mois, d.trimestre, d.id_semaine, d.jour_ouvre,
       d.jour_ferie, f.id_temps, t.heure, t.libelle AS demi_heure, t.tranche, t.periode_tarifaire,
       c.id_compteur, c.statut, cl.code_client, cl.nom_client, tc.segment,
       z.code_zone, z.quartier, z.commune, r.nom_region AS region,
       f.kwh, f.montant_estime, f.est_heure_pleine, f.est_impute
FROM dw.fait_consommation f
JOIN dw.dim_date d USING (id_date)
JOIN dw.dim_temps t USING (id_temps)
JOIN dw.dim_compteur c USING (sk_compteur)
JOIN dw.dim_client cl USING (id_client)
JOIN dw.dim_type_client tc USING (id_type_client)
JOIN dw.dim_zone z ON z.id_zone = f.id_zone
JOIN dw.dim_region r USING (id_region);

-- -----------------------------------------------------------------------------
-- DATAMART COMMERCIAL
-- -----------------------------------------------------------------------------
-- Consommation mensuelle par zone et segment (grain : mois x zone x segment)
CREATE MATERIALIZED VIEW dm_commercial.mv_conso_mensuelle AS
SELECT d.annee, d.mois, d.annee_mois, d.trimestre,
       r.nom_region AS region, z.commune, z.quartier AS zone, z.id_zone, tc.segment,
       sum(f.kwh)                                              AS kwh,
       sum(f.kwh) FILTER (WHERE NOT f.est_heure_pleine)        AS kwh_hc,
       sum(f.kwh) FILTER (WHERE t.tranche = 'Pointe du soir')  AS kwh_pointe,
       count(*)                                                AS nb_demi_heures,
       count(*) FILTER (WHERE t.tranche = 'Pointe du soir')    AS nb_demi_heures_pointe,
       sum(f.montant_estime)                                   AS ca_estime_fcfa,
       count(DISTINCT c.id_compteur)                           AS nb_compteurs
FROM dw.fait_consommation f
JOIN dw.dim_date d USING (id_date)
JOIN dw.dim_temps t USING (id_temps)
JOIN dw.dim_compteur c USING (sk_compteur)
JOIN dw.dim_client cl USING (id_client)
JOIN dw.dim_type_client tc USING (id_type_client)
JOIN dw.dim_zone z ON z.id_zone = f.id_zone
JOIN dw.dim_region r USING (id_region)
GROUP BY d.annee, d.mois, d.annee_mois, d.trimestre, r.nom_region, z.commune, z.quartier,
         z.id_zone, tc.segment;
CREATE INDEX ON dm_commercial.mv_conso_mensuelle (annee, mois);

-- Profil de charge moyen : kWh moyen par compteur et par demi-heure
CREATE MATERIALIZED VIEW dm_commercial.mv_profil_horaire AS
SELECT d.annee, r.nom_region AS region, tc.segment, t.id_temps, t.libelle AS demi_heure, t.heure,
       t.tranche,
       CASE WHEN d.jour_ferie OR d.jour_semaine = 7 THEN 'Dimanche / férié'
            WHEN d.jour_semaine = 6 THEN 'Samedi' ELSE 'Jour ouvré' END AS type_jour,
       sum(f.kwh) AS kwh, count(*) AS nb_mesures, avg(f.kwh) AS kwh_moyen
FROM dw.fait_consommation f
JOIN dw.dim_date d USING (id_date)
JOIN dw.dim_temps t USING (id_temps)
JOIN dw.dim_client cl USING (id_client)
JOIN dw.dim_type_client tc USING (id_type_client)
JOIN dw.dim_zone z ON z.id_zone = f.id_zone
JOIN dw.dim_region r USING (id_region)
GROUP BY 1, 2, 3, 4, 5, 6, 7, 8;

-- Consommation journalière par région et segment, avec la météo du jour
CREATE MATERIALIZED VIEW dm_commercial.mv_conso_meteo_jour AS
WITH conso AS (
    SELECT f.id_date, z.id_region, tc.segment, sum(f.kwh) AS kwh,
           count(DISTINCT f.sk_compteur) AS nb_compteurs
    FROM dw.fait_consommation f
    JOIN dw.dim_zone z ON z.id_zone = f.id_zone
    JOIN dw.dim_client cl USING (id_client)
    JOIN dw.dim_type_client tc USING (id_type_client)
    GROUP BY 1, 2, 3
), meteo AS (
    SELECT id_date, id_region, avg(temperature) AS temperature_moy, max(temperature) AS temperature_max,
           avg(humidite) AS humidite_moy, sum(precipitations_mm) AS precipitations_mm,
           mode() WITHIN GROUP (ORDER BY categorie) AS categorie_dominante
    FROM dw.dim_meteo GROUP BY 1, 2
)
SELECT d.date, d.annee, d.mois, d.jour_ouvre, r.nom_region AS region, c.segment,
       c.kwh, c.kwh / c.nb_compteurs AS kwh_par_compteur, c.nb_compteurs,
       round(m.temperature_moy, 1) AS temperature_moy, m.temperature_max,
       round(m.humidite_moy, 0) AS humidite_moy, m.precipitations_mm, m.categorie_dominante
FROM conso c JOIN meteo m USING (id_date, id_region)
JOIN dw.dim_date d USING (id_date) JOIN dw.dim_region r USING (id_region);

-- -----------------------------------------------------------------------------
-- DATAMART TECHNIQUE
-- -----------------------------------------------------------------------------
-- Qualité de service par zone et par mois (base de SAIDI / SAIFI)
CREATE MATERIALIZED VIEW dm_technique.mv_qualite_service_zone AS
WITH clients_zone AS (
    SELECT id_zone, count(*) AS nb_clients FROM dw.dim_client GROUP BY id_zone
)
SELECT d.annee, d.mois, d.annee_mois, r.nom_region AS region, z.commune, z.quartier AS zone,
       z.id_zone, cz.nb_clients,
       count(i.id_incident)                                    AS nb_coupures,
       coalesce(sum(i.duree_minutes * i.nb_clients_impactes), 0) AS minutes_clients_coupes,
       coalesce(sum(i.nb_clients_impactes), 0)                 AS clients_impactes,
       coalesce(sum(i.duree_minutes), 0)                       AS minutes_coupure
FROM dw.dim_zone z
JOIN dw.dim_region r USING (id_region)
JOIN clients_zone cz USING (id_zone)
CROSS JOIN (SELECT DISTINCT annee, mois, annee_mois FROM dw.dim_date
            WHERE id_date BETWEEN (SELECT min(id_date) FROM dw.fait_incidents)
                              AND (SELECT max(id_date) FROM dw.fait_incidents)) d
LEFT JOIN (dw.fait_incidents i JOIN dw.dim_date di USING (id_date))
       ON i.id_zone = z.id_zone AND di.annee = d.annee AND di.mois = d.mois
GROUP BY d.annee, d.mois, d.annee_mois, r.nom_region, z.commune, z.quartier, z.id_zone, cz.nb_clients;

-- Consommation journalière par compteur (historique pour le tableau opérationnel)
CREATE MATERIALIZED VIEW dm_technique.mv_conso_journaliere_compteur AS
SELECT c.id_compteur, f.id_date, d.date, sum(f.kwh) AS kwh,
       count(*) FILTER (WHERE f.est_impute) AS demi_heures_imputees
FROM dw.fait_consommation f
JOIN dw.dim_compteur c USING (sk_compteur)
JOIN dw.dim_date d USING (id_date)
GROUP BY c.id_compteur, f.id_date, d.date;
CREATE INDEX ON dm_technique.mv_conso_journaliere_compteur (id_compteur, date);

-- Consommation hebdomadaire par compteur et moyenne glissante sur les 4 semaines
-- précédentes (semaines complètes uniquement : 336 demi-heures)
CREATE MATERIALIZED VIEW dm_technique.mv_conso_hebdo_compteur AS
WITH hebdo AS (
    SELECT c.id_compteur, d.id_semaine, min(d.date) AS debut_semaine,
           sum(f.kwh) AS kwh_sem, count(*) AS nb_demi_heures
    FROM dw.fait_consommation f
    JOIN dw.dim_compteur c USING (sk_compteur)
    JOIN dw.dim_date d USING (id_date)
    GROUP BY c.id_compteur, d.id_semaine
)
SELECT h.*,
       avg(kwh_sem) OVER w AS moy_4s,
       count(*) OVER w AS nb_semaines_ref
FROM hebdo h
WHERE nb_demi_heures = 336
WINDOW w AS (PARTITION BY id_compteur ORDER BY id_semaine ROWS BETWEEN 4 PRECEDING AND 1 PRECEDING);
CREATE INDEX ON dm_technique.mv_conso_hebdo_compteur (id_compteur, id_semaine);

-- Compteurs suspects : chute > 70 % par rapport à la moyenne des 4 semaines précédentes.
-- Une ligne par compteur, avec l'épisode le plus récent et une estimation de la perte.
CREATE MATERIALIZED VIEW dm_technique.mv_compteurs_suspects AS
WITH alertes AS (
    SELECT *, 1 - kwh_sem / nullif(moy_4s, 0) AS taux_chute
    FROM dm_technique.mv_conso_hebdo_compteur
    WHERE nb_semaines_ref = 4 AND kwh_sem < 0.3 * moy_4s
), synthese AS (
    SELECT id_compteur, count(*) AS nb_semaines_alerte, min(debut_semaine) AS premiere_alerte,
           max(debut_semaine) AS derniere_alerte,
           (array_agg(taux_chute ORDER BY id_semaine DESC))[1] AS taux_chute_recent,
           (array_agg(moy_4s ORDER BY id_semaine))[1] AS kwh_sem_reference
    FROM alertes GROUP BY id_compteur
), derniere_semaine AS (
    SELECT DISTINCT ON (id_compteur) id_compteur, kwh_sem AS kwh_derniere_semaine
    FROM dm_technique.mv_conso_hebdo_compteur ORDER BY id_compteur, id_semaine DESC
)
SELECT s.id_compteur, cl.code_client, cl.nom_client, tc.segment, z.quartier AS zone, z.commune,
       r.nom_region AS region, c.statut AS statut_actuel, c.modele,
       s.premiere_alerte, s.derniere_alerte, s.nb_semaines_alerte,
       round(100 * s.taux_chute_recent, 1) AS chute_pct,
       round(s.kwh_sem_reference, 1) AS kwh_sem_reference,
       round(ds.kwh_derniere_semaine, 1) AS kwh_derniere_semaine,
       -- toujours en anomalie la dernière semaine connue ?
       (ds.kwh_derniere_semaine < 0.3 * s.kwh_sem_reference) AS anomalie_en_cours,
       round(greatest(s.kwh_sem_reference * ((dmax.dmax - s.premiere_alerte) / 7.0 + 1)
             - coalesce(cj.kwh_depuis, 0), 0), 0) AS kwh_perdus_estimes,
       CASE WHEN s.nb_semaines_alerte >= 4 THEN 'Haute'
            WHEN s.nb_semaines_alerte >= 2 THEN 'Moyenne' ELSE 'Basse' END AS priorite
FROM synthese s
JOIN derniere_semaine ds USING (id_compteur)
JOIN dw.dim_compteur c ON c.id_compteur = s.id_compteur AND c.est_courant
JOIN LATERAL (SELECT max(date) AS dmax FROM dm_technique.mv_conso_journaliere_compteur
              WHERE id_compteur = s.id_compteur) dmax ON true
LEFT JOIN LATERAL (SELECT sum(kwh) AS kwh_depuis FROM dm_technique.mv_conso_journaliere_compteur j
                   WHERE j.id_compteur = s.id_compteur AND j.date >= s.premiere_alerte) cj ON true
JOIN LATERAL (SELECT f.id_client, f.id_zone FROM dw.fait_consommation f
              JOIN dw.dim_compteur c2 USING (sk_compteur)
              WHERE c2.id_compteur = s.id_compteur LIMIT 1) fk ON true
JOIN dw.dim_client cl ON cl.id_client = fk.id_client
JOIN dw.dim_type_client tc USING (id_type_client)
JOIN dw.dim_zone z ON z.id_zone = fk.id_zone
JOIN dw.dim_region r USING (id_region);

-- -----------------------------------------------------------------------------
-- Indicateurs mensuels (KPI) avec comparaison N-1 : base des cartes KPI
-- -----------------------------------------------------------------------------
CREATE VIEW dm_commercial.v_kpi_mensuel AS
WITH m AS (
    SELECT annee, mois, annee_mois,
           sum(kwh) / 1000 AS conso_mwh, sum(kwh_hc) / 1000 AS conso_hc_mwh,
           sum(kwh_pointe) / nullif(sum(nb_demi_heures_pointe), 0)
             / nullif(sum(kwh) / sum(nb_demi_heures), 0) AS facteur_pointe,
           sum(ca_estime_fcfa) AS ca_estime_fcfa
    FROM dm_commercial.mv_conso_mensuelle GROUP BY annee, mois, annee_mois
), q AS (
    SELECT annee, mois, sum(minutes_clients_coupes) AS minutes_clients,
           sum(clients_impactes) AS clients_impactes, sum(nb_coupures) AS nb_coupures
    FROM dm_technique.mv_qualite_service_zone GROUP BY annee, mois
), n AS (SELECT count(*) AS nb_clients FROM dw.dim_client)
SELECT m.annee, m.mois, m.annee_mois, round(m.conso_mwh, 1) AS conso_mwh,
       round(p.conso_mwh, 1) AS conso_mwh_n1,
       round(100 * (m.conso_mwh - p.conso_mwh) / p.conso_mwh, 1) AS variation_pct,
       round(100 * m.conso_hc_mwh / m.conso_mwh, 1) AS part_hc_pct,
       round(m.facteur_pointe, 2) AS facteur_pointe,
       round(m.ca_estime_fcfa / 1e6, 1) AS ca_estime_mfcfa,
       round(p.ca_estime_fcfa / 1e6, 1) AS ca_estime_mfcfa_n1,
       q.nb_coupures,
       round(q.minutes_clients / n.nb_clients, 1) AS saidi_min_client,
       round(q.clients_impactes::numeric / n.nb_clients, 2) AS saifi
FROM m LEFT JOIN m p ON p.annee = m.annee - 1 AND p.mois = m.mois
LEFT JOIN q ON q.annee = m.annee AND q.mois = m.mois
CROSS JOIN n;
