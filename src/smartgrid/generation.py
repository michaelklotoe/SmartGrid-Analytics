"""Génération des données simulées (option B du sujet).

Produit un jeu de données réaliste pour un distributeur d'électricité au Bénin :
  * 4 régions / communes (Cotonou, Porto-Novo, Abomey-Calavi, Parakou) et leurs quartiers ;
  * N compteurs intelligents (ménages, commerces, industries, administrations) ;
  * une mesure toutes les 30 minutes sur 24 mois (année N-1 = 2024, année N = 2025) ;
  * la météo horaire par région, les tarifs (avec un changement de prix => SCD type 2) ;
  * des coupures, des valeurs manquantes, des valeurs aberrantes et des anomalies
    (fraudes, pannes) injectées volontairement, avec une « vérité terrain » pour
    mesurer ensuite la qualité de la détection.

Le générateur est déterministe : la même graine donne exactement les mêmes données,
donc les mêmes chiffres dans le rapport et dans le notebook.
"""
from __future__ import annotations

import unicodedata

import numpy as np
import pandas as pd

from . import config

# ---------------------------------------------------------------------------
# Référentiels géographiques
# ---------------------------------------------------------------------------
REGIONS = [
    # code, nom de la région (département), commune chef-lieu, lat, lon, poids
    ("LIT", "Littoral", "Cotonou", 6.3703, 2.3912, 0.45),
    ("ATL", "Atlantique", "Abomey-Calavi", 6.4485, 2.3557, 0.25),
    ("OUE", "Ouémé", "Porto-Novo", 6.4969, 2.6289, 0.15),
    ("BOR", "Borgou", "Parakou", 9.3372, 2.6303, 0.15),
]

QUARTIERS = {
    "Cotonou": ["Akpakpa", "Cadjèhoun", "Fidjrossè", "Gbégamey", "Zogbo", "Dantokpa",
                "Agla", "Houéyiho", "Sikècodji", "Haie Vive"],
    "Abomey-Calavi": ["Godomey", "Akassato", "Togba", "Zinvié", "Ouèdo", "Tankpè",
                      "Calavi-Centre"],
    "Porto-Novo": ["Ouando", "Djègan-Kpèvi", "Tokpota", "Houinmè", "Avakpa", "Dowa"],
    "Parakou": ["Banikanni", "Zongo", "Albarika", "Titirou", "Ladjifarani", "Tourou"],
}

# Zones dont le réseau est volontairement « fragile » (plus de coupures, sous-tension)
ZONES_FRAGILES = {"Akpakpa", "Dantokpa", "Godomey", "Zinvié", "Ouando", "Banikanni", "Zongo"}
# Zones à forte activité économique (plus de commerces / industries)
ZONES_ACTIVITE = {"Akpakpa": "industrie", "Dantokpa": "commerce", "Zongo": "commerce",
                  "Gbégamey": "commerce", "Godomey": "industrie", "Haie Vive": "commerce",
                  "Avakpa": "administration", "Cadjèhoun": "administration"}

SEGMENTS = [
    # code, libellé, part, conso moyenne kWh/jour, sigma log, sensibilité thermique (/°C > 26)
    ("MEN", "Ménage", 0.78, 8.0, 0.45, 0.035),
    ("COM", "Commerce", 0.15, 30.0, 0.50, 0.050),
    ("IND", "Industrie", 0.02, 250.0, 0.40, 0.010),
    ("ADM", "Administration", 0.05, 60.0, 0.40, 0.060),
]

TARIFS = [
    # code, libellé, segment, HP, HC, date_effet (FCFA/kWh, valeurs fictives)
    ("BT-DOM", "Basse tension domestique", "MEN", 118, 92, "2023-01-01"),
    ("BT-PRO", "Basse tension professionnel", "COM", 135, 105, "2023-01-01"),
    ("MT-IND", "Moyenne tension industriel", "IND", 110, 80, "2023-01-01"),
    ("BT-ADM", "Basse tension administration", "ADM", 130, 100, "2023-01-01"),
    # Révision tarifaire du 1er juillet 2025 => nouvelle version (SCD type 2)
    ("BT-DOM", "Basse tension domestique", "MEN", 125, 95, "2025-07-01"),
    ("BT-PRO", "Basse tension professionnel", "COM", 145, 108, "2025-07-01"),
    ("MT-IND", "Moyenne tension industriel", "IND", 118, 82, "2025-07-01"),
    ("BT-ADM", "Basse tension administration", "ADM", 138, 104, "2025-07-01"),
]

MODELES = ["Hexing HXE310", "Itron ACE6000", "Landis+Gyr E350", "Kaifa MA110", "Inhemeter DDZY"]

# Jours fériés du Bénin (fêtes religieuses mobiles : dates approximatives)
FERIES = {
    "2024-01-01": "Jour de l'an", "2024-01-10": "Fête du Vodoun", "2024-04-01": "Lundi de Pâques",
    "2024-04-10": "Ramadan (Korité)", "2024-05-01": "Fête du travail", "2024-05-09": "Ascension",
    "2024-05-20": "Lundi de Pentecôte", "2024-06-16": "Tabaski", "2024-08-01": "Fête de l'indépendance",
    "2024-08-15": "Assomption", "2024-09-15": "Maouloud", "2024-10-26": "Fête des forces armées",
    "2024-11-01": "Toussaint", "2024-11-30": "Fête nationale", "2024-12-25": "Noël",
    "2025-01-01": "Jour de l'an", "2025-01-10": "Fête du Vodoun", "2025-03-31": "Ramadan (Korité)",
    "2025-04-21": "Lundi de Pâques", "2025-05-01": "Fête du travail", "2025-05-29": "Ascension",
    "2025-06-06": "Tabaski", "2025-06-09": "Lundi de Pentecôte", "2025-08-01": "Fête de l'indépendance",
    "2025-08-15": "Assomption", "2025-09-04": "Maouloud", "2025-10-26": "Fête des forces armées",
    "2025-11-01": "Toussaint", "2025-11-30": "Fête nationale", "2025-12-25": "Noël",
}

PRENOMS = ["Koffi", "Afi", "Kossi", "Akossiwa", "Sèna", "Mawuli", "Codjo", "Ablawa", "Rachidi",
           "Fatoumata", "Yacoubou", "Aminatou", "Gildas", "Bernadette", "Romaric", "Prisca",
           "Hervé", "Nafissatou", "Ulrich", "Chimène", "Sabi", "Bio", "Orou", "Salamatou",
           "Mathias", "Eudoxie", "Fiacre", "Roukayath", "Landry", "Adjoa"]
NOMS = ["Houngbédji", "Agossou", "Dossou", "Kpossou", "Hounkpatin", "Ahouansou", "Zinsou",
        "Gbaguidi", "Adjovi", "Tossou", "Akpovi", "Sossou", "Bio Tchané", "Orou Guiwa",
        "Sabi Yérima", "Soumanou", "Fagla", "Lokossou", "Dansou", "Hounsa", "Assogba",
        "Medegan", "Tchokpon", "Alapini", "Gnonlonfoun", "Affo", "Badarou", "Chabi"]
COMMERCES = ["Boutique", "Pharmacie", "Restaurant", "Supermarché", "Quincaillerie",
             "Atelier de couture", "Salon de coiffure", "Imprimerie", "Boulangerie", "Maquis"]
INDUSTRIES = ["Brasserie", "Cimenterie", "Usine d'égrenage", "Huilerie", "Unité de transformation",
              "Fabrique de glace", "Usine de jus", "Scierie"]
ADMINISTRATIONS = ["Mairie", "Lycée", "Centre de santé", "Direction départementale",
                   "Commissariat", "CEG", "Recette des impôts", "Université"]


# ---------------------------------------------------------------------------
# Profils de charge (48 demi-heures) par segment et type de jour
# ---------------------------------------------------------------------------
def _profil(points: dict[float, float]) -> np.ndarray:
    """Interpole un profil horaire à partir de points (heure -> niveau relatif)."""
    h = np.arange(48) / 2 + 0.25
    xs, ys = zip(*sorted(points.items()))
    xs = np.r_[np.array(xs) - 24, xs, np.array(xs) + 24]
    ys = np.r_[ys, ys, ys]
    return np.interp(h, xs, ys)


PROFILS = {
    "MEN": {0: _profil({0: .55, 4: .45, 6: .80, 7.5: .95, 9: .60, 13: .65, 17: .80, 19: 1.6,
                        20.5: 1.85, 22: 1.3, 23.5: .75}),
            1: _profil({0: .60, 5: .45, 7: .70, 10: .90, 13: .95, 17: .95, 19: 1.65, 20.5: 1.9,
                        22: 1.35, 23.5: .80}),
            2: _profil({0: .65, 6: .50, 8: .75, 11: 1.0, 14: 1.0, 17: .95, 19: 1.6, 20.5: 1.8,
                        22: 1.3, 23.5: .80})},
    # commerces béninois : boutiques, maquis et restaurants ouverts tard le soir
    "COM": {0: _profil({0: .20, 6: .22, 7.5: .5, 10: .9, 13: 1.0, 16: 1.0, 18: 1.4, 20: 1.55,
                        21.5: 1.05, 23: .30}),
            1: _profil({0: .22, 7: .30, 10: .9, 13: 1.0, 17: 1.1, 19: 1.6, 21: 1.5, 23: .35}),
            2: _profil({0: .20, 9: .30, 12: .55, 16: .60, 19: 1.1, 21: .9, 23: .25})},
    "IND": {0: _profil({0: .40, 5: .45, 6: 1.1, 12: 1.2, 18: 1.15, 21.5: 1.0, 22.5: .45}),
            1: _profil({0: .35, 6: .55, 12: .70, 14: .65, 16: .40, 22: .35}),
            2: _profil({0: .30, 12: .32, 23: .30})},
    "ADM": {0: _profil({0: .12, 6.5: .15, 7.5: .7, 9: 1.25, 13: 1.4, 15: 1.35, 17: .9, 18.5: .25,
                        23: .12}),
            1: _profil({0: .12, 8: .14, 12: .2, 23: .12}),
            2: _profil({0: .12, 23: .12})},
}
# Normalisation : moyenne du profil « jour ouvré » = 1
for seg in PROFILS:
    m = PROFILS[seg][0].mean()
    for t in PROFILS[seg]:
        PROFILS[seg][t] = PROFILS[seg][t] / m

CROISSANCE_2025 = {"LIT": 0.04, "ATL": 0.09, "OUE": 0.06, "BOR": 0.03}


# ---------------------------------------------------------------------------
# Météo horaire
# ---------------------------------------------------------------------------
T_MOIS_SUD = [27.5, 28.5, 29.0, 28.8, 28.0, 26.8, 26.0, 25.8, 26.3, 27.0, 27.8, 27.6]
T_MOIS_NORD = [26.0, 28.5, 30.5, 30.0, 28.3, 26.5, 25.5, 25.2, 25.7, 26.5, 26.5, 25.5]
P_PLUIE_SUD = [.05, .10, .20, .35, .50, .55, .30, .20, .35, .40, .20, .05]
P_PLUIE_NORD = [.00, .02, .08, .20, .40, .55, .65, .70, .60, .30, .03, .00]


def generer_meteo(rng: np.random.Generator, heures: pd.DatetimeIndex) -> pd.DataFrame:
    jours = heures.normalize().unique()
    lignes = []
    for code, _, _, _, _, _ in REGIONS:
        nord = code == "BOR"
        t_mois = np.array(T_MOIS_NORD if nord else T_MOIS_SUD)
        p_pluie = np.array(P_PLUIE_NORD if nord else P_PLUIE_SUD)
        # anomalie journalière AR(1)
        anomalie = np.zeros(len(jours))
        for i in range(1, len(jours)):
            anomalie[i] = 0.7 * anomalie[i - 1] + rng.normal(0, 0.8)
        mois_j = jours.month.values - 1
        harmattan = np.isin(jours.month.values, [12, 1, 2])
        rechauffement = np.where(jours.year.values == 2025, 0.4, 0.0)
        t_jour = t_mois[mois_j] + anomalie + rechauffement
        pleut = rng.random(len(jours)) < p_pluie[mois_j]
        cumul = np.where(pleut, rng.exponential(14, len(jours)), 0.0)
        heure_orage = rng.integers(13, 23, len(jours))

        h = np.arange(24)
        cycle = np.cos((h - 14.5) / 24 * 2 * np.pi)              # max ~14h30, min ~2h30
        amplitude = np.where(harmattan, 8.0, 5.5) if nord else np.full(len(jours), 3.5)
        temp = t_jour[:, None] + amplitude[:, None] * cycle[None, :]
        precip = np.zeros((len(jours), 24))
        for k in np.where(pleut)[0]:
            duree = rng.integers(1, 5)
            debut = heure_orage[k]
            heures_pluie = np.arange(debut, min(debut + duree, 24))
            parts = rng.dirichlet(np.ones(len(heures_pluie)))
            precip[k, heures_pluie] = cumul[k] * parts
            temp[k, heures_pluie] -= rng.uniform(2, 4)
        hum_base = np.where(nord, np.where(harmattan, 28, 70), np.where(harmattan, 72, 82))
        humid = np.clip(np.asarray(hum_base, dtype=float)[:, None] - 1.6 * (temp - t_jour[:, None])
                        + rng.normal(0, 3, temp.shape) + (precip > 0) * 10, 12, 100)
        temp = temp + rng.normal(0, 0.4, temp.shape)

        df = pd.DataFrame({
            "code_region": code,
            "date": np.repeat(jours.date, 24),
            "heure": np.tile(h, len(jours)),
            "temperature": temp.ravel().round(1),
            "humidite": humid.ravel().round(0).astype(int),
            "precipitations_mm": precip.ravel().round(1),
        })
        lignes.append(df)
    meteo = pd.concat(lignes, ignore_index=True)
    mois = pd.to_datetime(meteo["date"]).dt.month
    cat = np.select(
        [meteo.precipitations_mm >= 1.0,
         (meteo.humidite < 40) & mois.isin([12, 1, 2]),
         meteo.temperature >= 33, meteo.temperature >= 30, meteo.temperature < 24],
        ["Pluvieux", "Harmattan", "Très chaud", "Chaud", "Frais"], default="Modéré")
    meteo["categorie"] = cat
    return meteo


# ---------------------------------------------------------------------------
# Générateur principal
# ---------------------------------------------------------------------------
def generer(n_compteurs: int | None = None, graine: int | None = None,
            ecrire: bool = True, verbeux: bool = True) -> dict[str, pd.DataFrame]:
    n = n_compteurs or config.N_COMPTEURS
    rng = np.random.default_rng(graine if graine is not None else config.GRAINE)
    config.assurer_dossiers()
    log = print if verbeux else (lambda *a, **k: None)

    debut, fin = pd.Timestamp(config.DATE_DEBUT), pd.Timestamp(config.DATE_FIN)
    slots = pd.date_range(debut, fin + pd.Timedelta(hours=23, minutes=30), freq="30min")
    n_slots = len(slots)
    jours = pd.date_range(debut, fin, freq="D")
    n_jours = len(jours)

    # ---- géographie --------------------------------------------------------
    regions = pd.DataFrame(REGIONS, columns=["code_region", "nom_region", "chef_lieu",
                                             "latitude", "longitude", "poids"])
    zones = []
    for code, _, commune, lat, lon, _ in REGIONS:
        for q in QUARTIERS[commune]:
            abrev = unicodedata.normalize("NFKD", q).encode("ascii", "ignore").decode()[:3].upper()
            zones.append({"code_zone": f"{code}-{abrev}{len(zones):02d}", "quartier": q,
                          "commune": commune, "code_region": code,
                          "latitude": round(lat + rng.normal(0, 0.02), 4),
                          "longitude": round(lon + rng.normal(0, 0.02), 4),
                          "fragile": q in ZONES_FRAGILES})
    zones = pd.DataFrame(zones)

    # ---- clients & compteurs ------------------------------------------------
    w_region = regions.set_index("code_region")["poids"]
    w_zone = zones["code_region"].map(w_region) / zones.groupby("code_region")["code_zone"] \
        .transform("count")
    w_zone = (w_zone / w_zone.sum()).values
    idx_zone = rng.choice(len(zones), size=n, p=w_zone)

    seg_codes = [s[0] for s in SEGMENTS]
    seg_parts = np.array([s[2] for s in SEGMENTS])
    segs = []
    for iz in idx_zone:
        p = seg_parts.copy()
        orient = ZONES_ACTIVITE.get(zones.quartier[iz])
        if orient:
            p[seg_codes.index({"commerce": "COM", "industrie": "IND",
                               "administration": "ADM"}[orient])] *= 3
        segs.append(rng.choice(seg_codes, p=p / p.sum()))
    segs = np.array(segs)

    def nom_client(seg, quartier):
        if seg == "MEN":
            return f"{rng.choice(PRENOMS)} {rng.choice(NOMS)}"
        if seg == "COM":
            return f"{rng.choice(COMMERCES)} {rng.choice(NOMS)}"
        if seg == "IND":
            return f"{rng.choice(INDUSTRIES)} {rng.choice(['SA', 'SARL', 'du Bénin'])} {quartier}"
        return f"{rng.choice(ADMINISTRATIONS)} de {quartier}"

    puissances = {"MEN": [3, 6, 9], "COM": [9, 12, 18, 36], "IND": [160, 250, 400, 630],
                  "ADM": [36, 60, 100, 160]}
    tarif_seg = {t[2]: t[0] for t in TARIFS}
    date_pose = pd.to_datetime("2018-01-01") + pd.to_timedelta(rng.integers(0, 2100, n), "D")
    # 7 % de compteurs posés pendant la période (nouveaux raccordements)
    nouveaux = rng.random(n) < 0.07
    date_pose = np.where(nouveaux, debut + pd.to_timedelta(rng.integers(30, 690, n), "D"),
                         date_pose)
    date_pose = pd.to_datetime(date_pose).normalize()

    clients = pd.DataFrame({
        "code_client": [f"CL{i + 1:06d}" for i in range(n)],
        "nom_client": [nom_client(s, zones.quartier[z]) for s, z in zip(segs, idx_zone)],
        "code_segment": segs,
        "code_zone": zones.code_zone.values[idx_zone],
        "puissance_souscrite_kva": [int(rng.choice(puissances[s])) for s in segs],
        "telephone": [f"+229 01 {rng.integers(40, 99)} {rng.integers(10, 99)} "
                      f"{rng.integers(10, 99)} {rng.integers(10, 99)}" for _ in range(n)],
        "date_creation": (date_pose - pd.to_timedelta(rng.integers(0, 40, n), "D")).date,
    })
    compteurs = pd.DataFrame({
        "id_compteur": [f"CPT-{i + 1:05d}" for i in range(n)],
        "code_client": clients.code_client,
        "modele": rng.choice(MODELES, n),
        "date_pose": date_pose.date,
        "code_zone": clients.code_zone,
        "code_tarif": [tarif_seg[s] for s in segs],
        "statut": "actif",
        "date_statut": date_pose.date,
    })
    types_client = pd.DataFrame([(s[0], s[1]) for s in SEGMENTS],
                                columns=["code_segment", "segment"])
    tarifs = pd.DataFrame(TARIFS, columns=["code_tarif", "libelle", "code_segment",
                                           "prix_kwh_hp", "prix_kwh_hc", "date_effet"])
    log(f"Référentiels : {len(regions)} régions, {len(zones)} zones, {n} clients/compteurs")

    # ---- météo -------------------------------------------------------------
    heures = pd.date_range(debut, fin + pd.Timedelta(hours=23), freq="h")
    meteo = generer_meteo(rng, heures)
    log(f"Météo horaire : {len(meteo):,} lignes".replace(",", " "))

    # ---- calendrier ----------------------------------------------------------
    feries = pd.DataFrame([(pd.Timestamp(d).date(), l) for d, l in FERIES.items()],
                          columns=["date", "libelle"])
    est_ferie_j = np.isin(jours.date, feries.date.values)
    dow = jours.dayofweek.values
    type_jour = np.where((dow == 6) | est_ferie_j, 2, np.where(dow == 5, 1, 0))  # 0 ouvré

    jour_idx = np.repeat(np.arange(n_jours), 48)
    demi_h = np.tile(np.arange(48), n_jours)
    heure_idx = jour_idx * 24 + demi_h // 2
    annee = slots.year.values

    temp_region = {c: meteo.loc[meteo.code_region == c, "temperature"].values for c in w_region.index}

    # ---- coupures --------------------------------------------------------------
    coupures = []
    compteurs_par_zone = {z: np.where(clients.code_zone.values == z)[0] for z in zones.code_zone}
    causes = ["Orage", "Surcharge transformateur", "Défaut câble souterrain",
              "Défaut ligne aérienne", "Maintenance programmée", "Délestage"]
    for _, zr in zones.iterrows():
        membres = compteurs_par_zone[zr.code_zone]
        if len(membres) == 0:
            continue
        for mois in pd.period_range(debut, fin, freq="M"):
            taux = 1.0
            if zr.fragile:
                taux *= 4.0 if mois.year == 2025 else 3.2      # les zones fragiles se dégradent
            else:
                taux *= 0.85 if mois.year == 2025 else 1.1    # amélioration ailleurs
            if zr.code_region == "BOR":
                taux *= 1.5
            if mois.month in (4, 5, 6, 9, 10):
                taux *= 1.6                                  # orages de saison des pluies
            for _ in range(rng.poisson(taux)):
                jour = mois.start_time + pd.Timedelta(days=int(rng.integers(0, mois.days_in_month)))
                h = rng.choice(24, p=np.r_[np.full(6, .02), np.full(12, .04), np.full(6, .07)] /
                               np.r_[np.full(6, .02), np.full(12, .04), np.full(6, .07)].sum())
                deb = jour + pd.Timedelta(hours=int(h), minutes=int(rng.integers(0, 60)))
                duree = int(np.clip(rng.lognormal(np.log(50), 0.9), 10, 600))
                cause = rng.choice(causes, p=[.25, .22, .12, .16, .10, .15])
                part = rng.uniform(0.3, 1.0)
                k = max(1, int(round(part * len(membres))))
                touches = rng.choice(membres, size=k, replace=False)
                coupures.append({"debut": deb, "fin": deb + pd.Timedelta(minutes=duree),
                                 "code_zone": zr.code_zone, "duree_minutes": duree,
                                 "nb_clients_impactes": k, "cause": cause,
                                 "compteurs": touches})
    coupures = pd.DataFrame(coupures).sort_values("debut").reset_index(drop=True)
    coupures = coupures[coupures.fin <= fin + pd.Timedelta(days=1)].reset_index(drop=True)
    coupures.insert(0, "id_coupure", [f"CP{i + 1:06d}" for i in range(len(coupures))])
    log(f"Coupures simulées : {len(coupures)}")

    # Facteur multiplicatif par compteur dû aux coupures (0 = coupé toute la demi-heure)
    facteur_coupure: dict[int, list] = {}
    t0 = slots[0]
    for c in coupures.itertuples():
        s_deb = (c.debut - t0) / pd.Timedelta(minutes=30)
        s_fin = (c.fin - t0) / pd.Timedelta(minutes=30)
        i0, i1 = int(np.floor(s_deb)), int(np.ceil(s_fin))
        idx = np.arange(i0, min(i1, n_slots))
        couvert = np.clip(np.minimum(idx + 1, s_fin) - np.maximum(idx, s_deb), 0, 1)
        for m in c.compteurs:
            facteur_coupure.setdefault(m, []).append((idx, couvert))

    # ---- anomalies (vérité terrain) -----------------------------------------
    verite = []
    candidats = np.where((segs != "IND") & (date_pose < pd.Timestamp("2024-06-01")))[0]
    choix = rng.choice(candidats, size=max(6, int(0.05 * n)), replace=False)
    n_fraude = int(len(choix) * 0.55)
    n_panne = int(len(choix) * 0.25)
    for j, m in enumerate(choix):
        if j < n_fraude:
            d0 = pd.Timestamp("2024-03-01") + pd.Timedelta(days=int(rng.integers(0, 640)))
            verite.append((m, "fraude", d0, fin, float(rng.uniform(0.06, 0.25))))
        elif j < n_fraude + n_panne:
            d0 = pd.Timestamp("2024-02-01") + pd.Timedelta(days=int(rng.integers(0, 650)))
            verite.append((m, "panne", d0, d0 + pd.Timedelta(days=int(rng.integers(14, 40))), 0.02))
        else:   # absence prolongée d'un ménage : chute réelle mais légitime (faux positif)
            d0 = pd.Timestamp("2024-02-01") + pd.Timedelta(days=int(rng.integers(0, 650)))
            verite.append((m, "absence_legitime", d0, d0 + pd.Timedelta(days=int(rng.integers(10, 25))),
                           float(rng.uniform(0.12, 0.30))))
    verite_df = pd.DataFrame(verite, columns=["idx", "type_anomalie", "date_debut", "date_fin",
                                              "facteur"])
    verite_df.insert(0, "id_compteur", compteurs.id_compteur.values[verite_df.idx])
    log(f"Anomalies injectées : {verite_df.type_anomalie.value_counts().to_dict()}")

    # ---- mesures ---------------------------------------------------------------
    seg_info = {s[0]: s for s in SEGMENTS}
    zone_region = zones.set_index("code_zone")["code_region"]
    zone_fragile = zones.set_index("code_zone")["fragile"]
    pose_slot = np.clip(((date_pose - t0) / pd.Timedelta(minutes=30)).values.astype(int), 0, None)
    blocs = []
    n_manq = n_aber = 0
    for m in range(n):
        seg = segs[m]
        _, _, _, moy, sig, sens = seg_info[seg]
        zc = clients.code_zone.values[m]
        reg = zone_region[zc]
        base = rng.lognormal(np.log(moy) - sig ** 2 / 2, sig)
        prof = np.stack([PROFILS[seg][t] for t in (0, 1, 2)])          # (3, 48)
        forme = prof[type_jour[jour_idx], demi_h]
        temp = temp_region[reg][heure_idx]
        f_temp = 1 + sens * np.clip(temp - 26, 0, None)
        croissance = np.where(annee == 2025, 1 + CROISSANCE_2025[reg] + rng.normal(0, 0.03), 1.0)
        f_jour = rng.lognormal(0, 0.08, n_jours)[jour_idx]
        bruit_sigma = {"MEN": .25, "COM": .15, "IND": .08, "ADM": .12}[seg]
        bruit = rng.lognormal(-bruit_sigma ** 2 / 2, bruit_sigma, n_slots)
        kwh = base / 48 * forme * f_temp * croissance * f_jour * bruit

        tension = 230 + rng.normal(0, 2.0, n_slots)
        if zone_fragile[zc]:
            pointe = (demi_h >= 37) & (demi_h <= 44)
            tension[pointe] -= rng.uniform(6, 16, pointe.sum())

        for idx, couvert in facteur_coupure.get(m, []):
            kwh[idx] *= (1 - couvert)
            tension[idx[couvert > 0.5]] = 0.0

        for r in verite_df[verite_df.idx == m].itertuples():
            a = int((r.date_debut - t0) / pd.Timedelta(minutes=30))
            b = int((r.date_fin + pd.Timedelta(days=1) - t0) / pd.Timedelta(minutes=30))
            kwh[a:b] *= r.facteur

        # valeurs aberrantes (pics de transmission, signes inversés)
        pics = rng.random(n_slots) < 0.0002
        kwh[pics] *= rng.uniform(15, 40, pics.sum())
        neg = rng.random(n_slots) < 0.00005
        kwh[neg] = -kwh[neg]
        n_aber += pics.sum() + neg.sum()

        garder = np.ones(n_slots, dtype=bool)
        garder[:pose_slot[m]] = False
        garder &= rng.random(n_slots) > 0.006                       # pertes isolées
        for _ in range(rng.poisson(1.2)):                           # rafales (panne de modem)
            a = rng.integers(0, n_slots)
            garder[a:a + rng.integers(6, 25)] = False
        n_manq += int((~garder[pose_slot[m]:]).sum())

        blocs.append(pd.DataFrame({
            "id_compteur": compteurs.id_compteur.values[m],
            "horodatage": slots[garder],
            "kwh": np.round(kwh[garder], 4).astype("float32"),
            "tension": np.round(tension[garder], 1).astype("float32"),
        }))
    mesures = pd.concat(blocs, ignore_index=True)
    mesures["id_compteur"] = mesures["id_compteur"].astype("category")
    log(f"Mesures : {len(mesures):,} lignes ({n_manq:,} demi-heures manquantes, "
        f"{n_aber} aberrantes injectées)".replace(",", " "))

    # ---- évolution du statut des compteurs (SCD type 2) ----------------------
    snap1 = compteurs.copy()
    # Quelques compteurs déjà passés en maintenance avant le premier chargement
    deja = rng.choice(n, size=max(2, n // 60), replace=False)
    snap1.loc[deja, "statut"] = "en_maintenance"
    snap1.loc[deja, "date_statut"] = (pd.Timestamp("2025-06-01") + pd.to_timedelta(
        rng.integers(0, 150, len(deja)), "D")).date
    snap2 = snap1.copy()
    fraudes = verite_df[verite_df.type_anomalie == "fraude"].idx.values
    en_controle = rng.choice(fraudes, size=min(len(fraudes), max(2, len(fraudes) // 2)), replace=False)
    autres = rng.choice(np.setdiff1d(np.arange(n), np.r_[en_controle, deja]),
                        size=max(3, n // 80), replace=False)
    dates_dec = (pd.Timestamp("2025-12-05") + pd.to_timedelta(rng.integers(0, 15, n), "D")).date
    snap2.loc[en_controle, "statut"] = "en_controle"
    snap2.loc[en_controle, "date_statut"] = dates_dec[en_controle]
    snap2.loc[autres, "statut"] = "suspendu"
    snap2.loc[autres, "date_statut"] = dates_dec[autres]
    snap2.loc[deja[: len(deja) // 2], "statut"] = "actif"            # retour de maintenance
    snap2.loc[deja[: len(deja) // 2], "date_statut"] = dates_dec[deja[: len(deja) // 2]]

    sorties = {
        "regions": regions.drop(columns="poids"), "zones": zones.drop(columns="fragile"),
        "types_client": types_client,
        # vérité de simulation (jamais lue par l'ETL) : zones rendues fragiles volontairement
        "zones_fragiles_simulation": zones.loc[zones.fragile, ["code_zone", "quartier", "commune"]],
        "clients": clients, "compteurs_2025-11-30": snap1, "compteurs_2025-12-31": snap2,
        "tarifs": tarifs, "meteo_horaire": meteo, "jours_feries": feries,
        "coupures": coupures.drop(columns="compteurs"),
        "coupures_compteurs": coupures[["id_coupure", "compteurs"]].explode("compteurs").assign(
            id_compteur=lambda d: compteurs.id_compteur.values[d.compteurs.astype(int)])
            .drop(columns="compteurs"),
        "verite_terrain_anomalies": verite_df.drop(columns="idx"),
        "mesures": mesures,
    }
    if ecrire:
        ecrire_fichiers(sorties, log)
    return sorties


def ecrire_fichiers(s: dict[str, pd.DataFrame], log=print):
    ref = config.REFERENTIELS
    src = config.SOURCES
    for nom in ("regions", "zones", "types_client", "clients", "compteurs_2025-11-30",
                "compteurs_2025-12-31", "tarifs", "meteo_horaire", "jours_feries"):
        s[nom].to_csv(ref / f"{nom}.csv", index=False)
    s["coupures"].to_csv(src / "coupures.csv", index=False)
    s["coupures_compteurs"].to_csv(src / "coupures_compteurs.csv", index=False)
    s["verite_terrain_anomalies"].to_csv(src / "verite_terrain_anomalies.csv", index=False)
    s["zones_fragiles_simulation"].to_csv(src / "zones_fragiles_simulation.csv", index=False)
    m = s["mesures"]
    coupe = pd.Timestamp(config.DEBUT_CASSANDRA)
    # Archive de l'ancien système (année N-1) : fichier CSV. Les exports de l'ancien
    # système contiennent quelques doublons, que l'ETL devra éliminer.
    archive = m[m.horodatage < coupe]
    doublons = archive.sample(frac=0.0002, random_state=config.GRAINE)
    archive = pd.concat([archive, doublons]).sort_values(["id_compteur", "horodatage"], kind="stable")
    archive.to_csv(src / "archive_mesures_2024.csv", index=False,
                                   float_format="%.4f", date_format="%Y-%m-%d %H:%M:%S")
    # Flux des compteurs pour l'année N : destiné à Cassandra
    m[m.horodatage >= coupe].to_csv(src / "flux_compteurs_2025.csv", index=False,
                                    float_format="%.4f", date_format="%Y-%m-%d %H:%M:%S")
    log(f"Fichiers écrits dans {config.DATA}")


if __name__ == "__main__":
    generer()
