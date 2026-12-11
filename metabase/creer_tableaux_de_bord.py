#!/usr/bin/env python3
"""Crée automatiquement les 3 tableaux de bord SmartGrid dans Metabase (API REST).

Usage :
    python3 metabase/creer_tableaux_de_bord.py                 # Metabase sur http://localhost:3000
    python3 metabase/creer_tableaux_de_bord.py --url http://localhost:3000 \
        --email admin@smartgrid.bj --mot-de-passe "SmartGrid2025!" \
        --pg-hote postgres --pg-base smartgrid
    python3 metabase/creer_tableaux_de_bord.py --exporter      # export JSON des tableaux de bord

Aucune dépendance : uniquement la bibliothèque standard Python.
Le script est idempotent : il remplace la collection « SmartGrid Analytics » s'il la retrouve.
Les titres des graphiques sont des MESSAGES calculés à partir des données
(ex. « La pointe du soir représente 22 % de la consommation »).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROUGE, ORANGE, VERT = "#ED6E6E", "#F9CF48", "#84BB4C"
REGIONS = ["Atlantique", "Borgou", "Littoral", "Ouémé"]
SEGMENTS = ["Ménage", "Commerce", "Industrie", "Administration"]


# =============================================================================
# Client API minimal
# =============================================================================
class Metabase:
    def __init__(self, url):
        self.url = url.rstrip("/")
        self.session = None

    def appel(self, methode, chemin, corps=None, ok_404=False):
        donnees = None if corps is None else json.dumps(corps).encode()
        req = urllib.request.Request(self.url + chemin, data=donnees, method=methode)
        req.add_header("Content-Type", "application/json")
        if self.session:
            req.add_header("X-Metabase-Session", self.session)
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                texte = r.read().decode()
                return json.loads(texte) if texte.strip() else None
        except urllib.error.HTTPError as e:
            if ok_404 and e.code == 404:
                return None
            raise RuntimeError(f"{methode} {chemin} -> {e.code} : {e.read().decode()[:600]}")

    def attendre(self, delai=600):
        t0 = time.time()
        while time.time() - t0 < delai:
            try:
                if self.appel("GET", "/api/health").get("status") == "ok":
                    return
            except Exception:
                pass
            print("  Metabase démarre…")
            time.sleep(10)
        raise RuntimeError("Metabase ne répond pas")

    def connexion(self, email, mdp):
        proprietes = self.appel("GET", "/api/session/properties")
        jeton = proprietes.get("setup-token")
        if jeton and not proprietes.get("has-user-setup"):
            print("  Première utilisation : création du compte administrateur")
            r = self.appel("POST", "/api/setup", {
                "token": jeton,
                "user": {"first_name": "Cellule", "last_name": "Data", "email": email,
                         "password": mdp, "site_name": "SmartGrid Analytics"},
                "prefs": {"site_name": "SmartGrid Analytics", "site_locale": "fr",
                          "allow_tracking": False}})
            self.session = r["id"]
        else:
            self.session = self.appel("POST", "/api/session",
                                      {"username": email, "password": mdp})["id"]

    def requete(self, id_base, sql):
        r = self.appel("POST", "/api/dataset", {"database": id_base, "type": "native",
                                               "native": {"query": sql}})
        if r.get("error"):
            raise RuntimeError(r["error"])
        return r["data"]["rows"]


# =============================================================================
# Définition des cartes (SQL natif, avec variables {{...}} reliées aux filtres)
# =============================================================================
def tag_texte(nom, libelle, defaut=None, requis=False):
    t = {"id": nom, "name": nom, "display-name": libelle, "type": "text"}
    if defaut is not None:
        t["default"] = defaut
    if requis:
        t["required"] = True
    return t


def tag_date(nom, libelle, defaut):
    return {"id": nom, "name": nom, "display-name": libelle, "type": "date", "default": defaut,
            "required": True}


def jauge(segments):
    return {"gauge.segments": [{"min": a, "max": b, "color": c, "label": l}
                               for a, b, c, l in segments]}


def fr(x, d=1, signe=False):
    """Nombre au format français : 8,9 ; +8,9."""
    t = f"{x:+.{d}f}" if signe else f"{x:.{d}f}"
    return t.replace(".", ",")


def cartes_strategiques(v):
    f_region = "[[AND region = {{region}}]]"
    f_seg = "[[AND segment = {{segment}}]]"
    f_rs = f_region + " " + f_seg
    return [
        dict(cle="s_variation", taille=(6, 5),
             nom=f"Consommation 2025 : {fr(v['variation'], signe=True)} % par rapport à 2024",
             description="KPI Variation N/N-1. Vert entre +3 % et +10 % (croissance soutenable "
                         "par le réseau), orange au-delà, rouge si baisse.",
             display="gauge", tags=["region", "segment"],
             sql=f"""SELECT round(100 * (sum(kwh) FILTER (WHERE annee = 2025)
                     / nullif(sum(kwh) FILTER (WHERE annee = 2024), 0) - 1), 1) AS variation_pct
                     FROM dm_commercial.mv_conso_mensuelle WHERE 1 = 1 {f_rs}""",
             viz=jauge([(-10, 0, ROUGE, "Baisse"), (0, 3, ORANGE, "Faible"),
                        (3, 10, VERT, "Objectif"), (10, 15, ORANGE, "Forte"), (15, 25, ROUGE, "Saturation")])),
        dict(cle="s_ca", taille=(6, 5),
             nom=f"CA estimé 2025 : {v['ca_2025']:.0f} M FCFA, {v['ca_atteinte']:.0f} % de l'objectif",
             description="Objectif = CA 2024 + 8 %. Vert ≥ 100 %, orange 95-100 %, rouge < 95 %.",
             display="gauge", tags=["region", "segment"],
             sql=f"""SELECT round(100 * sum(ca_estime_fcfa) FILTER (WHERE annee = 2025)
                     / (1.08 * sum(ca_estime_fcfa) FILTER (WHERE annee = 2024)), 1) AS atteinte_pct
                     FROM dm_commercial.mv_conso_mensuelle WHERE 1 = 1 {f_rs}""",
             viz=jauge([(80, 95, ROUGE, "< 95 %"), (95, 100, ORANGE, "95-100 %"),
                        (100, 115, VERT, "Atteint")])),
        dict(cle="s_saidi", taille=(6, 5),
             nom=(f"Chaque client a été privé d'électricité {v['saidi'] * 60:,.0f} min ".replace(",", " ")
                  + f"({fr(v['saidi'])} h) en 2025 (SAIDI)"),
             description="SAIDI (min/client) = Σ(durée × clients coupés) / nb clients. Objectif ≤ 720 min "
                         "(12 h) ; orange 720-1 200 min ; rouge > 1 200 min. Indicateur réseau : il se "
                         "filtre par région, pas par segment (une coupure touche tous les clients d'une zone).",
             display="gauge", tags=["region"],
             sql=f"""SELECT round(sum(minutes_clients_coupes)
                     / (SELECT sum(nb_clients) FROM (SELECT DISTINCT id_zone, nb_clients, region
                        FROM dm_technique.mv_qualite_service_zone WHERE 1 = 1 {f_region}) z), 0) AS saidi_min
                     FROM dm_technique.mv_qualite_service_zone WHERE annee = 2025 {f_region}""",
             viz=jauge([(0, 720, VERT, "≤ 720 min"), (720, 1200, ORANGE, "720-1 200 min"),
                        (1200, 2400, ROUGE, "> 1 200 min")])),
        dict(cle="s_suspects", taille=(6, 5),
             nom=f"{fr(v['taux_suspects'])} % des compteurs présentent une chute anormale en cours",
             description="Compteurs dont la consommation hebdomadaire reste inférieure à 30 % de "
                         "leur référence. Vert < 2 %, orange 2-5 %, rouge > 5 %.",
             display="gauge", tags=["region", "segment"],
             sql=f"""SELECT round(100.0 * count(*) FILTER (WHERE anomalie_en_cours)
                     / (SELECT sum(nb_compteurs) FROM dm_commercial.mv_conso_mensuelle
                        WHERE annee_mois = (SELECT max(annee_mois) FROM dm_commercial.mv_conso_mensuelle)
                        {f_rs}), 2) AS taux_pct
                     FROM dm_technique.mv_compteurs_suspects WHERE 1 = 1 {f_rs}""",
             viz=jauge([(0, 2, VERT, "< 2 %"), (2, 5, ORANGE, "2-5 %"), (5, 10, ROUGE, "> 5 %")])),
        dict(cle="s_evolution", taille=(14, 8),
             nom=(f"La consommation 2025 dépasse 2024 "
                  f"{'tous les mois' if v['mois_hausse'] == 12 else str(int(v['mois_hausse'])) + ' mois sur 12'}"
                  f" ; pic en {v['mois_max']}"),
             description="Consommation mensuelle (MWh), année N (2025) comparée à N-1 (2024).",
             display="line", tags=["region", "segment"],
             sql=f"""SELECT lpad(mois::text, 2, '0') || ' ' ||
                       (ARRAY['Jan','Fév','Mar','Avr','Mai','Juin','Juil','Août','Sep','Oct','Nov','Déc'])[mois] AS mois,
                       annee::text AS annee, round(sum(kwh) / 1000, 1) AS conso_mwh
                     FROM dm_commercial.mv_conso_mensuelle WHERE 1 = 1 {f_rs}
                     GROUP BY 1, 2 ORDER BY 1, 2""",
             viz={"graph.dimensions": ["mois", "annee"], "graph.metrics": ["conso_mwh"],
                  "graph.x_axis.title_text": "Mois", "graph.y_axis.title_text": "MWh",
                  "series_settings": {"2024": {"color": "#A7B5C3"}, "2025": {"color": "#509EE3"}}}),
        dict(cle="s_carte", taille=(10, 8),
             nom=f"{v['region_max']} concentre {v['part_region_max']:.0f} % de la consommation 2025",
             description="Consommation 2025 par quartier (taille de la bulle = MWh au survol).",
             display="map", tags=["region", "segment"],
             sql=f"""SELECT z.quartier, z.commune, m.region, z.latitude, z.longitude,
                       round(sum(m.kwh) / 1000, 1) AS conso_mwh_2025
                     FROM dm_commercial.mv_conso_mensuelle m JOIN dw.dim_zone z USING (id_zone)
                     WHERE m.annee = 2025 {f_region.replace('region', 'm.region', 1)} {f_seg.replace('segment', 'm.segment', 1)}
                     GROUP BY 1, 2, 3, 4, 5""",
             viz={"map.type": "pin", "map.latitude_column": "latitude",
                  "map.longitude_column": "longitude", "map.pin_type": "markers"}),
        dict(cle="s_ca_region", taille=(24, 7),
             nom=f"Le chiffre d'affaires estimé progresse de {v['ca_var']:.0f} % ; "
                 f"{v['region_ca_max']} tire la croissance",
             description="Chiffre d'affaires estimé (millions FCFA) = Σ kWh × prix HP/HC du tarif "
                         "en vigueur à la date de la mesure (SCD type 2).",
             display="bar", tags=["region", "segment"],
             sql=f"""SELECT region, annee::text AS annee, round(sum(ca_estime_fcfa) / 1e6, 1) AS ca_mfcfa
                     FROM dm_commercial.mv_conso_mensuelle WHERE 1 = 1 {f_rs}
                     GROUP BY 1, 2 ORDER BY 1, 2""",
             viz={"graph.dimensions": ["region", "annee"], "graph.metrics": ["ca_mfcfa"],
                  "graph.show_values": True, "graph.y_axis.title_text": "M FCFA",
                  "series_settings": {"2024": {"color": "#A7B5C3"}, "2025": {"color": "#509EE3"}}}),
    ]


def cartes_tactiques(v):
    f_reg = "[[AND region = {{region}}]]"
    f_seg = "[[AND segment = {{segment}}]]"
    return [
        dict(cle="t_profil", taille=(16, 8),
             nom=f"Chez les ménages, la pointe du soir consomme {fr(v['indice_pointe_men'])} fois "
                 f"la moyenne de la journée",
             description="Profil de charge moyen d'un compteur (kWh par demi-heure), jours ouvrés 2025.",
             display="line", tags=["region", "segment"],
             sql=f"""SELECT demi_heure, segment, round(sum(kwh) / sum(nb_mesures), 4) AS kwh_moyen
                     FROM dm_commercial.mv_profil_horaire
                     WHERE annee = 2025 AND type_jour = 'Jour ouvré' {f_reg} {f_seg}
                     GROUP BY 1, 2 ORDER BY 1, 2""",
             viz={"graph.dimensions": ["demi_heure", "segment"], "graph.metrics": ["kwh_moyen"],
                  "graph.y_axis.scale": "log", "graph.x_axis.title_text": "Demi-heure",
                  "graph.y_axis.title_text": "kWh moyen (échelle log)"}),
        dict(cle="t_pointe", taille=(8, 8),
             nom=f"Le facteur de pointe atteint {fr(v['facteur_pointe'], 2)}",
             description="Consommation moyenne d'une demi-heure de la tranche 18h-22h rapportée à la "
                         "moyenne de la journée. Vert < 1,2 ; orange 1,2-1,4 ; rouge > 1,4.",
             display="gauge", tags=["region", "segment"],
             sql=f"""SELECT round((sum(kwh) FILTER (WHERE tranche = 'Pointe du soir')
                       / sum(nb_mesures) FILTER (WHERE tranche = 'Pointe du soir'))
                       / (sum(kwh) / sum(nb_mesures)), 2) AS facteur_pointe
                     FROM dm_commercial.mv_profil_horaire WHERE annee = 2025 {f_reg} {f_seg}""",
             viz=jauge([(0.8, 1.2, VERT, "< 1,2"), (1.2, 1.4, ORANGE, "1,2-1,4"), (1.4, 2, ROUGE, "> 1,4")])),
        dict(cle="t_tranches", taille=(8, 8),
             nom=f"La pointe du soir représente {v['part_pointe']:.0f} % de la consommation "
                 f"en 4 heures",
             description="Consommation 2025 par tranche horaire et segment (MWh).",
             display="bar", tags=["region", "segment"],
             sql=f"""SELECT tranche, segment, round(sum(kwh) / 1000, 1) AS conso_mwh
                     FROM dm_commercial.mv_profil_horaire
                     WHERE annee = 2025 {f_reg} {f_seg}
                     GROUP BY 1, 2 ORDER BY min(id_temps), 2""",
             viz={"graph.dimensions": ["tranche", "segment"], "graph.metrics": ["conso_mwh"],
                  "stackable.stack_type": "stacked", "graph.y_axis.title_text": "MWh"}),
        dict(cle="t_meteo", taille=(8, 8),
             nom=f"Chaque °C de plus augmente la consommation des ménages de "
                 f"{fr(v['pct_degre_men'])} %",
             description="Consommation journalière moyenne par compteur selon la température moyenne "
                         "du jour (jours ouvrés 2025).",
             display="scatter", tags=["region", "segment"],
             sql=f"""SELECT temperature_moy, round(kwh_par_compteur, 3) AS kwh_par_compteur, segment
                     FROM dm_commercial.mv_conso_meteo_jour
                     WHERE annee = 2025 AND jour_ouvre {f_reg} {f_seg}""",
             viz={"graph.dimensions": ["temperature_moy", "segment"],
                  "graph.metrics": ["kwh_par_compteur"], "graph.y_axis.scale": "log",
                  "graph.x_axis.title_text": "Température moyenne du jour (°C)",
                  "graph.y_axis.title_text": "kWh / compteur / jour (log)"}),
        dict(cle="t_hc", taille=(8, 8),
             nom=f"Seulement {fr(v['part_hc'], 0)} % de la consommation passe en heures creuses "
                 f"(objectif 25 %) ; {v['segment_hc_max'].lower()}s en tête avec {fr(v['part_hc_max'], 0)} %",
             description="Part de la consommation 2025 réalisée en heures creuses (22h-6h). "
                         "Objectif réseau : 25 %.",
             display="bar", tags=["region", "segment"],
             sql=f"""SELECT segment, round(100 * sum(kwh_hc) / sum(kwh), 1) AS part_hc_pct
                     FROM dm_commercial.mv_conso_mensuelle WHERE annee = 2025 {f_reg} {f_seg}
                     GROUP BY 1 ORDER BY 2""",
             viz={"graph.dimensions": ["segment"], "graph.metrics": ["part_hc_pct"],
                  "graph.show_values": True, "graph.y_axis.title_text": "% en heures creuses",
                  "graph.goal_value": 25, "graph.show_goal": True, "graph.goal_label": "Objectif 25 %"}),
        dict(cle="t_zones", taille=(24, 8),
             nom=(f"{v['zone_saidi_max']} : {v['saidi_zone_max'] * 60:,.0f} min de coupure par client ".replace(",", " ")
                  + f"en 2025 ({v['saidi_zone_max']:.0f} h), {fr(v['ratio_saidi'])} fois la moyenne du réseau"),
             description="Classement des zones par SAIDI 2025 (minutes de coupure par client) et SAIFI "
                         "(nombre de coupures par client). Indicateurs réseau : filtre par région.",
             display="table", tags=["region"],
             sql=f"""SELECT rank() OVER (ORDER BY sum(minutes_clients_coupes)::numeric / max(nb_clients) DESC) AS rang,
                       zone, commune, region, max(nb_clients) AS clients, sum(nb_coupures) AS coupures,
                       round(sum(minutes_clients_coupes)::numeric / max(nb_clients)) AS saidi_min,
                       round(sum(minutes_clients_coupes)::numeric / max(nb_clients) / 60, 1) AS saidi_heures,
                       round(sum(clients_impactes)::numeric / max(nb_clients), 1) AS saifi
                     FROM dm_technique.mv_qualite_service_zone WHERE annee = 2025 {f_reg}
                     GROUP BY zone, commune, region ORDER BY rang LIMIT 10""",
             viz={"table.pivot": False,
                  "column_settings": {'["name","saidi_min"]': {"show_mini_bar": True}}}),
    ]


def cartes_operationnelles(v):
    fz = "[[AND region = {{region}}]] [[AND segment = {{segment}}]] [[AND zone = {{zone}}]]"
    return [
        dict(cle="o_nb", taille=(6, 4), nom="Compteurs en anomalie actuellement",
             description="Compteurs dont la dernière semaine reste sous 30 % de leur référence.",
             display="scalar", tags=["region", "segment", "zone"],
             sql=f"""SELECT count(*) AS compteurs FROM dm_technique.mv_compteurs_suspects
                     WHERE anomalie_en_cours {fz}"""),
        dict(cle="o_perte", taille=(6, 4), nom="Énergie non facturée estimée (MWh)",
             description="Σ (référence hebdomadaire × semaines depuis la 1re alerte − consommation "
                         "mesurée) pour les anomalies en cours.",
             display="scalar", tags=["region", "segment", "zone"],
             sql=f"""SELECT round(sum(kwh_perdus_estimes) / 1000, 1) AS mwh
                     FROM dm_technique.mv_compteurs_suspects WHERE anomalie_en_cours {fz}"""),
        dict(cle="o_zones", taille=(12, 4),
             nom=(f"{v['zone_suspects_max']} concentre {v['max_suspects_zone']:.0f} compteurs suspects"
                  if (v["max_suspects_zone"] or 0) >= 3 else
                  f"Les compteurs suspects sont dispersés dans {v['nb_zones_suspects']:.0f} zones : "
                  f"pas de foyer géographique"),
             description="Nombre de compteurs suspects (anomalie en cours) par zone.",
             display="row", tags=["region", "segment", "zone"],
             sql=f"""SELECT zone, count(*) AS compteurs FROM dm_technique.mv_compteurs_suspects
                     WHERE anomalie_en_cours {fz} GROUP BY zone ORDER BY 2 DESC"""),
        dict(cle="o_liste", taille=(24, 7),
             nom=f"{v['nb_suspects']} compteurs à contrôler en priorité "
                 f"(cliquer sur un compteur pour afficher son historique)",
             description="Liste triée par énergie perdue. Statut = statut actuel du compteur "
                         "(SCD2) : « en_controle » = contrôle déjà programmé.",
             display="table", tags=["region", "segment", "zone"],
             sql=f"""SELECT id_compteur, priorite, segment, zone, commune, statut_actuel,
                       premiere_alerte, chute_pct, kwh_sem_reference, kwh_derniere_semaine,
                       kwh_perdus_estimes, anomalie_en_cours
                     FROM dm_technique.mv_compteurs_suspects WHERE 1 = 1 {fz}
                     ORDER BY anomalie_en_cours DESC, kwh_perdus_estimes DESC""",
             viz={"column_settings": {'["name","chute_pct"]': {"suffix": " %"}}},
             clic="compteur"),
        dict(cle="o_historique", taille=(14, 8),
             nom="Historique de consommation journalière du compteur sélectionné",
             description="kWh par jour et moyenne glissante 28 jours. Une chute brutale et durable "
                         "signale une fraude probable ; une chute suivie d'un retour, une panne.",
             display="line", tags=["compteur"],
             sql="""SELECT date, round(kwh, 2) AS kwh_jour,
                      round(avg(kwh) OVER (ORDER BY date ROWS BETWEEN 27 PRECEDING AND CURRENT ROW), 2)
                        AS moyenne_28_jours
                    FROM dm_technique.mv_conso_journaliere_compteur
                    WHERE id_compteur = {{compteur}} ORDER BY date""",
             viz={"graph.dimensions": ["date"], "graph.metrics": ["kwh_jour", "moyenne_28_jours"],
                  "graph.y_axis.title_text": "kWh / jour"}),
        dict(cle="o_courbe", taille=(10, 8),
             nom="Courbe de charge du jour choisi (drill-through jusqu'à la demi-heure)",
             description="kWh par demi-heure du compteur à la date choisie, comparés à la médiane "
                         "des 4 mêmes jours de semaine précédents.",
             display="line", tags=["compteur", "jour"],
             sql="""WITH cpt AS (SELECT sk_compteur FROM dw.dim_compteur WHERE id_compteur = {{compteur}}),
                    jour AS (SELECT id_date, date FROM dw.dim_date WHERE date = {{jour}}),
                    ref AS (SELECT f.id_temps, percentile_cont(0.5) WITHIN GROUP (ORDER BY f.kwh) AS kwh
                            FROM dw.fait_consommation f JOIN dw.dim_date d USING (id_date)
                            WHERE f.sk_compteur IN (SELECT sk_compteur FROM cpt)
                              AND d.date IN (SELECT date - 7 * k FROM jour, generate_series(1, 4) k)
                            GROUP BY f.id_temps)
                    SELECT t.libelle AS demi_heure, round(f.kwh, 3) AS kwh_du_jour,
                           round(r.kwh::numeric, 3) AS kwh_habituel
                    FROM dw.fait_consommation f
                    JOIN dw.dim_temps t USING (id_temps)
                    LEFT JOIN ref r USING (id_temps)
                    WHERE f.sk_compteur IN (SELECT sk_compteur FROM cpt)
                      AND f.id_date = (SELECT id_date FROM jour)
                    ORDER BY f.id_temps""",
             viz={"graph.dimensions": ["demi_heure"], "graph.metrics": ["kwh_du_jour", "kwh_habituel"],
                  "graph.y_axis.title_text": "kWh / demi-heure"}),
    ]


TABLEAUX = [
    ("1 · Vue stratégique - Direction générale", cartes_strategiques,
     "**Direction générale** · décisions : investissements réseau, politique tarifaire, objectifs "
     "annuels. Jauges : vert = objectif atteint, orange = vigilance, rouge = action requise."),
    ("2 · Vue tactique - Commercial et technique", cartes_tactiques,
     "**Directions commerciale et technique** · décisions : offres par segment, campagnes heures "
     "creuses, priorisation de la maintenance dans les zones fragiles."),
    ("3 · Vue opérationnelle - Contrôle des pertes", cartes_operationnelles,
     "**Contrôle des pertes** · décision : quels compteurs contrôler cette semaine. Cliquez sur un "
     "identifiant de compteur dans la liste pour afficher son historique et sa courbe de charge."),
]


# =============================================================================
# Valeurs dynamiques pour les titres-messages
# =============================================================================
REQUETES_VALEURS = {
    "variation": "SELECT 100 * (sum(kwh) FILTER (WHERE annee = 2025) / sum(kwh) FILTER (WHERE annee = 2024) - 1) FROM dm_commercial.mv_conso_mensuelle",
    "ca_2025": "SELECT sum(ca_estime_fcfa) FILTER (WHERE annee = 2025) / 1e6 FROM dm_commercial.mv_conso_mensuelle",
    "ca_atteinte": "SELECT 100 * sum(ca_estime_fcfa) FILTER (WHERE annee = 2025) / (1.08 * sum(ca_estime_fcfa) FILTER (WHERE annee = 2024)) FROM dm_commercial.mv_conso_mensuelle",
    "ca_var": "SELECT 100 * (sum(ca_estime_fcfa) FILTER (WHERE annee = 2025) / sum(ca_estime_fcfa) FILTER (WHERE annee = 2024) - 1) FROM dm_commercial.mv_conso_mensuelle",
    "saidi": "SELECT sum(minutes_clients_coupes) / 60.0 / (SELECT count(*) FROM dw.dim_client) FROM dm_technique.mv_qualite_service_zone WHERE annee = 2025",
    "taux_suspects": "SELECT 100.0 * count(*) FILTER (WHERE anomalie_en_cours) / (SELECT count(*) FROM dw.dim_compteur WHERE est_courant) FROM dm_technique.mv_compteurs_suspects",
    "nb_suspects": "SELECT count(*) FILTER (WHERE anomalie_en_cours) FROM dm_technique.mv_compteurs_suspects",
    "mois_hausse": "SELECT count(*) FROM (SELECT mois FROM dm_commercial.mv_conso_mensuelle GROUP BY mois HAVING sum(kwh) FILTER (WHERE annee = 2025) > sum(kwh) FILTER (WHERE annee = 2024)) x",
    "mois_max": "SELECT (ARRAY['janvier','février','mars','avril','mai','juin','juillet','août','septembre','octobre','novembre','décembre'])[mois] FROM dm_commercial.mv_conso_mensuelle WHERE annee = 2025 GROUP BY mois ORDER BY sum(kwh) DESC LIMIT 1",
    "region_max": "SELECT region FROM dm_commercial.mv_conso_mensuelle WHERE annee = 2025 GROUP BY region ORDER BY sum(kwh) DESC LIMIT 1",
    "part_region_max": "SELECT 100 * max(s) / sum(s) FROM (SELECT sum(kwh) s FROM dm_commercial.mv_conso_mensuelle WHERE annee = 2025 GROUP BY region) x",
    "region_ca_max": "SELECT region FROM dm_commercial.mv_conso_mensuelle GROUP BY region ORDER BY sum(ca_estime_fcfa) FILTER (WHERE annee = 2025) - sum(ca_estime_fcfa) FILTER (WHERE annee = 2024) DESC LIMIT 1",
    "indice_pointe_men": "SELECT (sum(kwh) FILTER (WHERE tranche = 'Pointe du soir') / sum(nb_mesures) FILTER (WHERE tranche = 'Pointe du soir')) / (sum(kwh) / sum(nb_mesures)) FROM dm_commercial.mv_profil_horaire WHERE annee = 2025 AND segment = 'Ménage'",
    "facteur_pointe": "SELECT (sum(kwh) FILTER (WHERE tranche = 'Pointe du soir') / sum(nb_mesures) FILTER (WHERE tranche = 'Pointe du soir')) / (sum(kwh) / sum(nb_mesures)) FROM dm_commercial.mv_profil_horaire WHERE annee = 2025",
    "part_pointe": "SELECT 100 * sum(kwh_pointe) / sum(kwh) FROM dm_commercial.mv_conso_mensuelle WHERE annee = 2025",
    "pct_degre_men": "SELECT 100 * regr_slope(kwh_par_compteur, temperature_moy) / avg(kwh_par_compteur) FROM dm_commercial.mv_conso_meteo_jour WHERE segment = 'Ménage' AND jour_ouvre",
    "part_hc": "SELECT 100 * sum(kwh_hc) / sum(kwh) FROM dm_commercial.mv_conso_mensuelle WHERE annee = 2025",
    "segment_hc_max": "SELECT segment FROM dm_commercial.mv_conso_mensuelle WHERE annee = 2025 GROUP BY segment ORDER BY sum(kwh_hc) / sum(kwh) DESC LIMIT 1",
    "part_hc_max": "SELECT max(p) FROM (SELECT 100 * sum(kwh_hc) / sum(kwh) p FROM dm_commercial.mv_conso_mensuelle WHERE annee = 2025 GROUP BY segment) x",
    "max_suspects_zone": "SELECT coalesce(max(n), 0) FROM (SELECT count(*) n FROM dm_technique.mv_compteurs_suspects WHERE anomalie_en_cours GROUP BY zone) x",
    "nb_zones_suspects": "SELECT count(DISTINCT zone) FROM dm_technique.mv_compteurs_suspects WHERE anomalie_en_cours",
    "segment_hc_min": "SELECT segment FROM dm_commercial.mv_conso_mensuelle WHERE annee = 2025 GROUP BY segment ORDER BY sum(kwh_hc) / sum(kwh) LIMIT 1",
    "zone_saidi_max": "SELECT zone FROM dm_technique.mv_qualite_service_zone WHERE annee = 2025 GROUP BY zone ORDER BY sum(minutes_clients_coupes)::numeric / max(nb_clients) DESC LIMIT 1",
    "saidi_zone_max": "SELECT max(s) FROM (SELECT sum(minutes_clients_coupes)::numeric / max(nb_clients) / 60 s FROM dm_technique.mv_qualite_service_zone WHERE annee = 2025 GROUP BY zone) x",
    "ratio_saidi": "SELECT max(s) / (SELECT sum(minutes_clients_coupes)::numeric / (SELECT count(*) FROM dw.dim_client) FROM dm_technique.mv_qualite_service_zone WHERE annee = 2025) FROM (SELECT sum(minutes_clients_coupes)::numeric / max(nb_clients) s FROM dm_technique.mv_qualite_service_zone WHERE annee = 2025 GROUP BY zone) x",
    "zone_suspects_max": "SELECT coalesce((SELECT zone FROM dm_technique.mv_compteurs_suspects WHERE anomalie_en_cours GROUP BY zone ORDER BY count(*) DESC, zone LIMIT 1), '-')",
    "compteur_defaut": "SELECT id_compteur FROM dm_technique.mv_compteurs_suspects ORDER BY anomalie_en_cours DESC, kwh_perdus_estimes DESC LIMIT 1",
    "zones": "SELECT string_agg(quartier, '|' ORDER BY quartier) FROM dw.dim_zone",
}


def valeurs_dynamiques(executer) -> dict:
    v = {}
    for cle, sql in REQUETES_VALEURS.items():
        r = executer(sql)
        val = r[0][0] if r and r[0] else None
        v[cle] = float(val) if isinstance(val, (int, float)) or (
            isinstance(val, str) and re.fullmatch(r"-?\d+(\.\d+)?", val or "")) else val
    v["nb_suspects"] = int(v["nb_suspects"] or 0)
    return v


# =============================================================================
# Construction
# =============================================================================
PARAMETRES = {
    "region": {"name": "Région", "slug": "region", "type": "string/=", "sectionId": "string",
               "values_query_type": "list", "values_source_type": "static-list",
               "values_source_config": {"values": REGIONS}},
    "segment": {"name": "Segment", "slug": "segment", "type": "string/=", "sectionId": "string",
                "values_query_type": "list", "values_source_type": "static-list",
                "values_source_config": {"values": SEGMENTS}},
    "zone": {"name": "Zone", "slug": "zone", "type": "string/=", "sectionId": "string",
             "values_query_type": "list", "values_source_type": "static-list"},
    "compteur": {"name": "Compteur", "slug": "compteur", "type": "string/=", "sectionId": "string"},
    "jour": {"name": "Jour", "slug": "jour", "type": "date/single", "sectionId": "date"},
}
LIBELLES = {"region": "Région", "segment": "Segment", "zone": "Zone", "compteur": "Compteur",
            "jour": "Jour"}


def construire(mb: Metabase, id_base: int, v: dict) -> list[str]:
    # Collection dédiée (remplacée si elle existe déjà)
    for c in mb.appel("GET", "/api/collection"):
        if c.get("name") == "SmartGrid Analytics" and not c.get("archived"):
            mb.appel("PUT", f"/api/collection/{c['id']}", {"archived": True})
    coll = mb.appel("POST", "/api/collection", {"name": "SmartGrid Analytics",
                                                "description": "Projet M2 Data Science - IMSP"})["id"]
    defauts = {"compteur": v["compteur_defaut"], "jour": "2025-12-15"}
    PARAMETRES["zone"]["values_source_config"] = {"values": v["zones"].split("|")}
    urls = []
    for nom_tdb, fabrique, intro in TABLEAUX:
        cartes = fabrique(v)
        tags_utilises = sorted({t for c in cartes for t in c["tags"]},
                               key=list(PARAMETRES).index)
        params = []
        for t in tags_utilises:
            p = {"id": f"p_{t}", **PARAMETRES[t]}
            if t in defauts:
                p["default"] = defauts[t]
                p["required"] = True
            params.append(p)
        tdb = mb.appel("POST", "/api/dashboard", {"name": nom_tdb, "collection_id": coll,
                                                  "parameters": params})
        dashcards, ligne, col, haut_ligne = [], 3, 0, 0
        dashcards.append({"id": -1, "card_id": None, "row": 0, "col": 0, "size_x": 24, "size_y": 3,
                          "parameter_mappings": [],
                          "visualization_settings": {"text": intro, "virtual_card": {
                              "name": None, "display": "text", "visualization_settings": {},
                              "dataset_query": {}, "archived": False}}})
        for i, c in enumerate(cartes):
            tags = {}
            for t in c["tags"]:
                if t == "jour":
                    tags[t] = tag_date(t, LIBELLES[t], defauts["jour"])
                elif t == "compteur":
                    tags[t] = tag_texte(t, LIBELLES[t], defauts["compteur"], requis=True)
                else:
                    tags[t] = tag_texte(t, LIBELLES[t])
            viz = dict(c.get("viz", {}))
            viz["card.title"] = c["nom"]
            carte = mb.appel("POST", "/api/card", {
                "name": c["nom"], "description": c.get("description"), "display": c["display"],
                "collection_id": coll, "visualization_settings": viz,
                "dataset_query": {"database": id_base, "type": "native",
                                  "native": {"query": re.sub(r"\n\s+", "\n", c["sql"]).strip(),
                                             "template-tags": tags}}})
            largeur, hauteur = c["taille"]
            if col + largeur > 24:
                ligne, col, haut_ligne = ligne + haut_ligne, 0, 0
            vs = {}
            if c.get("clic"):
                pid = f"p_{c['clic']}"
                vs = {"column_settings": {'["name","id_compteur"]': {"click_behavior": {
                    "type": "crossfilter",
                    "parameterMapping": {pid: {"id": pid, "source": {"type": "column",
                                                                     "id": "id_compteur",
                                                                     "name": "id_compteur"},
                                               "target": {"type": "parameter", "id": pid}}}}}}}
            dashcards.append({
                "id": -(i + 2), "card_id": carte["id"], "row": ligne, "col": col,
                "size_x": largeur, "size_y": hauteur, "visualization_settings": vs,
                "parameter_mappings": [{"parameter_id": f"p_{t}", "card_id": carte["id"],
                                        "target": ["variable", ["template-tag", t]]}
                                       for t in c["tags"]]})
            col += largeur
            haut_ligne = max(haut_ligne, hauteur)
        try:
            mb.appel("PUT", f"/api/dashboard/{tdb['id']}", {"dashcards": dashcards})
        except RuntimeError:          # anciennes versions de Metabase (< 0.47)
            mb.appel("PUT", f"/api/dashboard/{tdb['id']}/cards", {"cards": dashcards})
        url = f"{mb.url}/dashboard/{tdb['id']}"
        urls.append(url)
        print(f"  ✔ {nom_tdb} ({len(cartes)} visuels) : {url}")
    return urls


def ajouter_base(mb: Metabase, args) -> int:
    for b in mb.appel("GET", "/api/database").get("data", []):
        if b["name"] == "SmartGrid DW":
            return b["id"]
    b = mb.appel("POST", "/api/database", {
        "engine": "postgres", "name": "SmartGrid DW", "is_full_sync": True,
        "details": {"host": args.pg_hote, "port": args.pg_port, "dbname": args.pg_base,
                    "user": args.pg_utilisateur, "password": args.pg_mot_de_passe, "ssl": False,
                    "schema-filters-type": "inclusion",
                    "schema-filters-patterns": "dw,dm_commercial,dm_technique,etl"}})
    return b["id"]


def exporter(mb: Metabase, dossier: Path):
    dossier.mkdir(parents=True, exist_ok=True)
    for c in mb.appel("GET", "/api/collection"):
        if c.get("name") == "SmartGrid Analytics" and not c.get("archived"):
            items = mb.appel("GET", f"/api/collection/{c['id']}/items")
            items = items.get("data", items)
            for it in items:
                if it["model"] == "dashboard":
                    d = mb.appel("GET", f"/api/dashboard/{it['id']}")
                    nom = re.sub(r"[^A-Za-z0-9]+", "_", d["name"]).strip("_")
                    (dossier / f"{nom}.json").write_text(json.dumps(d, indent=2, ensure_ascii=False),
                                                         encoding="utf-8")
                    print(f"  exporté : {nom}.json")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--url", default="http://localhost:3000")
    p.add_argument("--email", default="admin@smartgrid.bj")
    p.add_argument("--mot-de-passe", default="SmartGrid2025!")
    p.add_argument("--pg-hote", default="postgres", help="hôte PostgreSQL VU PAR METABASE")
    p.add_argument("--pg-port", type=int, default=5432)
    p.add_argument("--pg-base", default="smartgrid")
    p.add_argument("--pg-utilisateur", default="postgres")
    p.add_argument("--pg-mot-de-passe", default="postgres")
    p.add_argument("--exporter", action="store_true", help="exporter les tableaux de bord en JSON")
    a = p.parse_args()

    mb = Metabase(a.url)
    print("Connexion à Metabase…")
    mb.attendre()
    mb.connexion(a.email, a.mot_de_passe)
    if a.exporter:
        exporter(mb, Path(__file__).parent / "export")
        return
    id_base = ajouter_base(mb, a)
    print(f"Base « SmartGrid DW » : id {id_base}")
    v = valeurs_dynamiques(lambda sql: mb.requete(id_base, sql))
    urls = construire(mb, id_base, v)
    print("\nTableaux de bord prêts. Identifiants Metabase :", a.email, "/", a.mot_de_passe)
    for u in urls:
        print("  ", u)


if __name__ == "__main__":
    sys.exit(main())
