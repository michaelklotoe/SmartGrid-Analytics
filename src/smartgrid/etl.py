"""Partie C - Processus ETL incrémental (Extraction -> Staging -> Transformation -> DW).

Déroulé d'un lot :
  0. lecture de etl.etl_log : la fenêtre du lot commence le lendemain du dernier
     chargement réussi (chargement incrémental) ;
  1. extraction des référentiels (CSV) et des mesures (archive CSV / Cassandra) vers le staging ;
  2. chargement des dimensions (MERGE, SCD type 2 sur compteur et tarif) ;
  3. pour chaque mois : transformation des mesures (doublons, valeurs négatives et
     aberrantes, grille complète des demi-heures, interpolation, rattachement météo,
     tranche horaire, montant estimé, clés de substitution) puis chargement des faits ;
  4. chargement des incidents (coupures) ;
  5. contrôles qualité + rapport HTML ;
  6. rafraîchissement des vues matérialisées ; clôture du lot dans etl_log.
"""
from __future__ import annotations

import time
from datetime import date, timedelta

import numpy as np
import pandas as pd

from . import config, qualite
from .db import Base
from .sources import SourceMesures, lire_meteo, lire_referentiels

FIN_INFINIE = pd.Timestamp("2262-04-11")      # borne max des Timestamp pandas


def initialiser_entrepot(base: Base, verbeux=True):
    """Crée (ou recrée) les schémas, le staging, l'entrepôt et les tables de pilotage."""
    for f in ("00_schemas.sql", "01_staging.sql", "02_dw.sql", "03_etl_pilotage.sql"):
        t = base.executer_fichier(config.SQL / f)
        if verbeux:
            print(f"  {f:<24} exécuté en {t:.2f} s")


class ETL:
    def __init__(self, base: Base, source_operationnelle, verbeux: bool = True):
        self.base = base
        self.sources = SourceMesures(source_operationnelle)
        self.log = print if verbeux else (lambda *a, **k: None)

    # ------------------------------------------------------------------ journal
    def _ouvrir_lot(self, debut, fin) -> int:
        return int(self.base.valeur(
            f"INSERT INTO etl.etl_log (periode_debut, periode_fin) "
            f"VALUES ('{debut}', '{fin}') RETURNING id_lot"))

    def _fermer_lot(self, id_lot, statut, stats=None, message=None, duree=None):
        s = stats or {}

        def lit(v):                       # littéral SQL sûr
            if v is None:
                return "NULL"
            if isinstance(v, str):
                return "'" + v.replace("'", "''") + "'"
            return str(v)

        champs = {
            "statut": statut, "lignes_extraites": s.get("extraites"),
            "lignes_chargees": s.get("chargees"), "lignes_imputees": s.get("imputees"),
            "lignes_rejetees": s.get("rejetees"), "incidents_charges": s.get("incidents"),
            "kwh_source": s.get("kwh_source"), "kwh_cible": s.get("kwh_cible"),
            "duree_secondes": None if duree is None else round(duree, 1),
            "message": (message or "")[:2000],
        }
        sets = ", ".join(f"{k} = {lit(v)}" for k, v in champs.items())
        self.base.executer(f"UPDATE etl.etl_log SET {sets}, fin_execution = now() "
                           f"WHERE id_lot = {id_lot}")

    def derniere_date_chargee(self):
        v = self.base.valeur("SELECT max(periode_fin) FROM etl.etl_log WHERE statut = 'SUCCES'")
        return None if v is None or pd.isna(v) else pd.Timestamp(v).date()

    # --------------------------------------------------------------- exécution
    def executer_lot(self, date_fin: str, snapshot_compteurs: str) -> dict:
        t0 = time.perf_counter()
        fin = pd.Timestamp(date_fin).date()
        derniere = self.derniere_date_chargee()
        debut = derniere + timedelta(days=1) if derniere else pd.Timestamp(config.DATE_DEBUT).date()
        id_lot = self._ouvrir_lot(debut, fin)
        self.log(f"=== Lot {id_lot} : période {debut} -> {fin} "
                 f"(dernier chargement réussi : {derniere or 'aucun'}) ===")
        if debut > fin:
            self._fermer_lot(id_lot, "RIEN_A_CHARGER", {"extraites": 0, "chargees": 0},
                             "Aucune nouvelle période depuis le dernier chargement réussi",
                             time.perf_counter() - t0)
            self.log("Rien à charger : l'entrepôt est déjà à jour.")
            return {"id_lot": id_lot, "statut": "RIEN_A_CHARGER"}
        try:
            stats = self._executer(id_lot, debut, fin, snapshot_compteurs)
            duree = time.perf_counter() - t0
            self._fermer_lot(id_lot, "SUCCES", stats, "Lot chargé", duree)
            stats.update(id_lot=id_lot, statut="SUCCES", duree=duree)
            self.log(f"Lot {id_lot} terminé en {duree:.0f} s")
            return stats
        except Exception as e:
            self._fermer_lot(id_lot, "ECHEC", message=f"{type(e).__name__}: {e}",
                             duree=time.perf_counter() - t0)
            raise

    def _executer(self, id_lot, debut, fin, snapshot) -> dict:
        b = self.base
        # 1. Extraction des référentiels -> staging -------------------------------
        ref = lire_referentiels(snapshot)
        meteo = lire_meteo(debut, fin)
        b.executer("TRUNCATE staging.stg_regions, staging.stg_zones, staging.stg_types_client, "
                   "staging.stg_clients, staging.stg_compteurs, staging.stg_tarifs, "
                   "staging.stg_meteo, staging.stg_jours_feries, staging.stg_coupures, "
                   "staging.stg_mesures")
        for nom, table in [("regions", "stg_regions"), ("zones", "stg_zones"),
                           ("types_client", "stg_types_client"), ("clients", "stg_clients"),
                           ("compteurs", "stg_compteurs"), ("tarifs", "stg_tarifs"),
                           ("jours_feries", "stg_jours_feries")]:
            b.copier(ref[nom], f"staging.{table}")
        b.copier(meteo.assign(date=meteo.date.dt.date), "staging.stg_meteo")
        self.log(f"1. Staging : référentiels ({len(ref['compteurs'])} compteurs, snapshot "
                 f"{snapshot}) + {len(meteo):,} relevés météo".replace(",", " "))

        # 2. Dimensions -------------------------------------------------------------
        b.executer("SELECT dw.generer_dim_date('2023-01-01', '2026-12-31')")
        b.executer_fichier(config.SQL / "etl" / "10_dimensions.sql")
        b.executer_fichier(config.SQL / "etl" / "20_scd2.sql")
        lk = self._lookups(ref)
        self.log(f"2. Dimensions chargées : {len(lk['compteurs'])} versions de compteur, "
                 f"{len(lk['tarifs'])} versions de tarif")

        # 3. Faits de consommation, mois par mois -------------------------------------
        b.executer(f"SELECT dw.creer_partitions_mois('{debut}', '{fin}')")
        total = {k: 0 for k in ("extraites", "doublons", "negatives", "aberrantes", "manquantes",
                                "imputees_interp", "imputees_profil", "chargees", "attendues")}
        total["kwh_source"] = 0.0
        par_mois = []
        compteurs = sorted(ref["compteurs"].id_compteur)
        for m in pd.period_range(debut, fin, freq="M"):
            j0 = max(m.start_time.date(), debut)
            j1 = min(m.end_time.date(), fin)
            jours = [d.date() for d in pd.date_range(j0, j1)]
            t = time.perf_counter()
            src = self.sources.pour(j0)
            brut = src.mesures(compteurs, jours)
            b.copier(brut.assign(source=src.nom, id_lot=id_lot),
                     "staging.stg_mesures", ["id_compteur", "horodatage", "kwh", "tension",
                                             "source", "id_lot"])
            faits, rejets, st = transformer(brut, jours, lk, id_lot)
            mode = self._charger_faits(faits, m, j0, j1)
            if len(rejets):
                b.copier(rejets, "etl.rejets")
            for k in total:
                total[k] += st[k]
            par_mois.append({"mois": str(m), "source": src.nom, **st})
            self.log(f"3. {m} [{src.nom:<11}] extraites {st['extraites']:>8,}  rejetées "
                     f"{st['doublons'] + st['negatives'] + st['aberrantes']:>4}  imputées "
                     f"{st['imputees_interp'] + st['imputees_profil']:>6,}  chargées "
                     f"{st['chargees']:>8,}  {mode:<9} ({time.perf_counter() - t:4.1f} s)".replace(",", " "))

        # 4. Incidents -------------------------------------------------------------------
        regions = list(ref["regions"].code_region)
        coupures = []
        for m in pd.period_range(debut, fin, freq="M"):
            j0, j1 = max(m.start_time.date(), debut), min(m.end_time.date(), fin)
            src = self.sources.pour(j0)
            c = src.coupures(regions, [d.date() for d in pd.date_range(j0, j1)])
            coupures.append(c.assign(source=src.nom))
        coupures = pd.concat(coupures, ignore_index=True)
        b.copier(coupures, "staging.stg_coupures", ["id_coupure", "debut", "fin", "code_zone",
                                                    "duree_minutes", "nb_clients_impactes",
                                                    "cause", "source"])
        n_inc = int(b.valeur(f"""
            WITH ins AS (
              INSERT INTO dw.fait_incidents (code_coupure, id_date, id_temps, id_zone, horodatage_debut,
                     horodatage_fin, duree_minutes, nb_clients_impactes, cause, id_lot)
              SELECT s.id_coupure, to_char(s.debut, 'YYYYMMDD')::int,
                     extract(hour FROM s.debut)::int * 2 + (extract(minute FROM s.debut)::int / 30),
                     z.id_zone, s.debut, s.fin, s.duree_minutes, s.nb_clients_impactes, s.cause, {id_lot}
              FROM staging.stg_coupures s JOIN dw.dim_zone z USING (code_zone)
              ON CONFLICT (code_coupure) DO NOTHING RETURNING 1)
            SELECT count(*) FROM ins"""))
        self.log(f"4. Incidents : {len(coupures)} coupures extraites, {n_inc} chargées")

        # 5. Contrôles qualité --------------------------------------------------------------
        stats = {**total, "extraites": total["extraites"], "incidents": n_inc,
                 "incidents_source": len(coupures),
                 "rejetees": total["doublons"] + total["negatives"] + total["aberrantes"],
                 "imputees": total["imputees_interp"] + total["imputees_profil"],
                 "par_mois": par_mois, "periode": (debut, fin)}
        stats["kwh_cible"] = float(b.valeur(
            f"SELECT coalesce(sum(kwh) FILTER (WHERE NOT est_impute), 0) FROM dw.fait_consommation "
            f"WHERE id_lot = {id_lot}"))
        stats["kwh_source"] = round(stats["kwh_source"], 4)
        chemin = qualite.controler_et_rapporter(b, id_lot, stats)
        self.log(f"5. Contrôles qualité enregistrés, rapport : {chemin}")

        # 6. Datamarts -------------------------------------------------------------------------
        t = time.perf_counter()
        qualite.rafraichir_datamarts(b)
        self.log(f"6. Datamarts rafraîchis en {time.perf_counter() - t:.1f} s")
        return stats

    def _charger_faits(self, faits, m, j0, j1) -> str:
        """Charge les faits d'un mois.

        Mois complet : « échange de partition ». Les lignes sont chargées par COPY dans une
        table de travail sans clé étrangère ni index (très rapide), puis la table est
        attachée comme partition du mois : PostgreSQL vérifie alors les clés étrangères
        en une seule passe ensembliste et construit les index, au lieu de contrôler
        6 clés étrangères ligne par ligne. Une reprise remplace la partition entière.
        Mois partiel (chargement au fil de l'eau) : DELETE de la période puis COPY direct.
        """
        b = self.base
        id0, id1 = int(j0.strftime("%Y%m%d")), int(j1.strftime("%Y%m%d"))
        if j0 != m.start_time.date() or j1 != m.end_time.date():
            b.executer(f"DELETE FROM dw.fait_consommation WHERE id_date BETWEEN {id0} AND {id1}")
            b.copier(faits, "dw.fait_consommation")
            return "COPY"
        nom = f"fait_consommation_{m.year}_{m.month:02d}"
        a = int(m.start_time.strftime("%Y%m%d"))
        z = int((m.end_time + pd.Timedelta(days=1)).strftime("%Y%m%d"))
        b.executer(f"""
            DROP TABLE IF EXISTS dw.{nom}_chg;
            CREATE TABLE dw.{nom}_chg (LIKE dw.fait_consommation INCLUDING DEFAULTS INCLUDING CONSTRAINTS);
            ALTER TABLE dw.{nom}_chg ADD CONSTRAINT {nom}_bornes CHECK (id_date >= {a} AND id_date < {z});""")
        b.copier(faits, f"dw.{nom}_chg")
        b.executer(f"""
            ALTER TABLE dw.fait_consommation DETACH PARTITION dw.{nom};
            DROP TABLE dw.{nom};
            ALTER TABLE dw.{nom}_chg RENAME TO {nom};
            ALTER TABLE dw.fait_consommation ATTACH PARTITION dw.{nom} FOR VALUES FROM ({a}) TO ({z});""")
        return "PARTITION"

    def _lookups(self, ref) -> dict:
        b = self.base
        cpt = b.df("SELECT sk_compteur, id_compteur, date_pose, date_debut, date_fin "
                   "FROM dw.dim_compteur")
        for c in ("date_pose", "date_debut"):
            cpt[c] = pd.to_datetime(cpt[c])
        cpt["date_fin"] = pd.to_datetime(cpt["date_fin"].astype(str).replace("9999-12-31",
                                                                              "2262-04-11"))
        tar = b.df("SELECT sk_tarif, code_tarif, prix_kwh_hp, prix_kwh_hc, date_debut, date_fin "
                   "FROM dw.dim_tarif")
        tar["date_debut"] = pd.to_datetime(tar["date_debut"])
        tar["date_fin"] = pd.to_datetime(tar["date_fin"].astype(str).replace("9999-12-31",
                                                                             "2262-04-11"))
        for c in ("prix_kwh_hp", "prix_kwh_hc"):
            tar[c] = tar[c].astype(float)
        clients = b.df("SELECT id_client, code_client FROM dw.dim_client")
        zones = b.df("SELECT z.id_zone, z.code_zone, z.id_region FROM dw.dim_zone z")
        meteo = b.df("SELECT id_meteo, id_region, id_date, heure FROM dw.dim_meteo")
        temps = b.df("SELECT id_temps, est_heure_pleine FROM dw.dim_temps ORDER BY id_temps")
        snap = ref["compteurs"][["id_compteur", "code_client", "code_zone", "code_tarif"]]
        snap = (snap.merge(clients, on="code_client").merge(zones, on="code_zone"))
        return {"compteurs": cpt, "tarifs": tar, "snap": snap, "meteo": meteo,
                "hp": temps.est_heure_pleine.map(lambda x: x in (True, "t", "true")).to_numpy()}


# ---------------------------------------------------------------------------
# Transformation (fonction pure : testable indépendamment de toute base)
# ---------------------------------------------------------------------------
def _longueur_trous(na: pd.Series, groupe: pd.Series) -> np.ndarray:
    """Longueur de la séquence de valeurs manquantes à laquelle appartient chaque ligne."""
    debut_bloc = (na != na.shift()) | (groupe != groupe.shift())
    bloc = debut_bloc.cumsum()
    taille = na.groupby(bloc).transform("size")
    return np.where(na, taille, 0)


def transformer(brut: pd.DataFrame, jours: list[date], lk: dict, id_lot: int):
    st = {}
    d = brut[["id_compteur", "horodatage", "kwh"]].copy()
    d["id_compteur"] = d["id_compteur"].astype(str)
    d["horodatage"] = pd.to_datetime(d["horodatage"])
    d["kwh"] = d["kwh"].astype(float)
    st["extraites"] = len(d)
    rejets = []

    # a) Doublons (même compteur, même demi-heure) : on garde la première occurrence
    dup = d.duplicated(["id_compteur", "horodatage"], keep="first")
    rejets.append(d[dup].assign(motif="doublon"))
    d = d[~dup].sort_values(["id_compteur", "horodatage"]).reset_index(drop=True)
    st["doublons"] = int(dup.sum())

    # b) Valeurs physiquement impossibles (énergie négative)
    neg = d.kwh < 0
    rejets.append(d[neg].assign(motif="valeur_negative"))
    d.loc[neg, "kwh"] = np.nan
    st["negatives"] = int(neg.sum())

    # c) Valeurs aberrantes : comparaison à la médiane locale (fenêtre de 3 h centrée),
    #    avec un plancher égal à la moitié de la médiane mensuelle du compteur
    #    (évite les faux positifs juste après une coupure, où la médiane locale vaut 0).
    g = d.groupby("id_compteur", sort=False)["kwh"]
    med_locale = g.transform(lambda s: s.rolling(7, center=True, min_periods=3).median())
    med_compteur = g.transform("median")
    reference = np.maximum(med_locale.fillna(med_compteur), 0.5 * med_compteur).clip(lower=0.01)
    aber = d.kwh > config.FACTEUR_ABERRANT * reference
    rejets.append(d[aber].assign(motif="valeur_aberrante"))
    d.loc[aber, "kwh"] = np.nan
    st["aberrantes"] = int(aber.sum())
    st["kwh_source"] = float(d.kwh.sum())          # somme de contrôle des valeurs retenues

    # d) Grille complète : 48 demi-heures par jour, pour chaque compteur posé
    creneaux = pd.date_range(pd.Timestamp(jours[0]), pd.Timestamp(jours[-1]) + pd.Timedelta(
        hours=23, minutes=30), freq="30min")
    poses = lk["compteurs"].groupby("id_compteur")["date_pose"].min()
    poses = poses[poses.index.isin(lk["snap"].id_compteur)]
    grille = pd.DataFrame({
        "id_compteur": np.repeat(poses.index.to_numpy(), len(creneaux)),
        "horodatage": np.tile(creneaux.to_numpy(), len(poses)),
    })
    grille = grille[grille.horodatage >= np.repeat(poses.to_numpy(), len(creneaux))]
    d = grille.merge(d, on=["id_compteur", "horodatage"], how="left")
    st["attendues"] = len(d)
    na = d.kwh.isna()
    st["manquantes"] = int(na.sum()) - st["negatives"] - st["aberrantes"]

    # e) Imputation : interpolation linéaire pour les trous <= 2 h, sinon profil moyen
    #    du compteur pour la même demi-heure et le même type de jour.
    trous = _longueur_trous(na, d.id_compteur)
    interp = d.groupby("id_compteur", sort=False)["kwh"].transform(
        lambda s: s.interpolate(limit_area="inside"))
    court = na & (trous <= config.TROU_MAX_INTERPOLATION) & interp.notna()
    d.loc[court, "kwh"] = interp[court]
    d["id_temps"] = (d.horodatage.dt.hour * 2 + d.horodatage.dt.minute // 30).astype("int16")
    d["ouvre"] = d.horodatage.dt.dayofweek < 5
    profil = d.groupby(["id_compteur", "id_temps", "ouvre"])["kwh"].transform("mean")
    profil2 = d.groupby(["id_compteur", "id_temps"])["kwh"].transform("mean")
    reste = d.kwh.isna()
    d.loc[reste, "kwh"] = profil[reste].fillna(profil2[reste]).fillna(0.0)
    d["est_impute"] = na.to_numpy()
    st["imputees_interp"] = int(court.sum())
    st["imputees_profil"] = int(reste.sum())

    # f) Enrichissement : clés de substitution, tranche, météo, montant
    h = d.horodatage
    d["id_date"] = (h.dt.year * 10000 + h.dt.month * 100 + h.dt.day).astype("int32")
    d["jour"] = h.dt.normalize()
    d["est_heure_pleine"] = lk["hp"][d.id_temps.to_numpy()]
    d = d.merge(lk["snap"][["id_compteur", "id_client", "id_zone", "id_region", "code_tarif"]],
                on="id_compteur", how="left")
    # SCD2 compteur : version en vigueur à la date de la mesure
    v = d[["id_compteur", "jour"]].drop_duplicates().merge(
        lk["compteurs"][["id_compteur", "sk_compteur", "date_debut", "date_fin"]], on="id_compteur")
    v = v[(v.jour >= v.date_debut) & (v.jour <= v.date_fin)][["id_compteur", "jour", "sk_compteur"]]
    d = d.merge(v, on=["id_compteur", "jour"], how="left")
    # SCD2 tarif : version en vigueur à la date de la mesure
    tv = d[["code_tarif", "jour"]].drop_duplicates().merge(lk["tarifs"], on="code_tarif")
    tv = tv[(tv.jour >= tv.date_debut) & (tv.jour <= tv.date_fin)]
    d = d.merge(tv[["code_tarif", "jour", "sk_tarif", "prix_kwh_hp", "prix_kwh_hc"]],
                on=["code_tarif", "jour"], how="left")
    # Météo de la région, même date et même heure
    d["heure"] = d.horodatage.dt.hour
    d = d.merge(lk["meteo"], on=["id_region", "id_date", "heure"], how="left")
    d["kwh"] = d["kwh"].round(4)
    prix = np.where(d.est_heure_pleine, d.prix_kwh_hp, d.prix_kwh_hc)
    d["montant_estime"] = (d.kwh * prix).round(2)
    d["id_lot"] = id_lot
    if d.sk_compteur.isna().any() or d.sk_tarif.isna().any():
        raise ValueError("Clé de substitution introuvable (compteur ou tarif) : vérifier les SCD2")

    colonnes = ["id_date", "id_temps", "sk_compteur", "id_client", "id_zone", "sk_tarif",
                "id_meteo", "kwh", "montant_estime", "est_heure_pleine", "est_impute", "id_lot"]
    faits = d[colonnes].copy()
    for c in ("sk_compteur", "id_client", "id_zone", "sk_tarif"):
        faits[c] = faits[c].astype("int64")
    faits["id_meteo"] = faits["id_meteo"].astype("Int64")
    st["chargees"] = len(faits)

    rej = pd.concat(rejets, ignore_index=True)
    rej = rej.assign(id_lot=id_lot)[["id_lot", "id_compteur", "horodatage", "kwh", "motif"]]
    return faits, rej, st
