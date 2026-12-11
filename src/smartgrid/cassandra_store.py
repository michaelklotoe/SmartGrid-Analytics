"""Partie A - Cassandra : création du schéma, chargement en masse, requêtes Q1 à Q4.

Les horodatages sont manipulés « naïfs » : le pilote les considère comme UTC à
l'écriture comme à la lecture, l'aller-retour est donc sans décalage.
"""
from __future__ import annotations

import re
import time
from datetime import date, datetime

import numpy as np
import pandas as pd

from . import config


# ---------------------------------------------------------------------------
# Connexion
# ---------------------------------------------------------------------------
def connecter(attente_max: int = 240, keyspace: str | None = None):
    """Se connecte au nœud Cassandra (attend qu'il soit prêt au démarrage)."""
    from cassandra.cluster import Cluster

    try:                                   # boucle d'événements libev si disponible
        from cassandra.io.libevreactor import LibevConnection as Connexion
    except Exception:                      # sinon asyncio (Python 3.12+)
        from cassandra.io.asyncioreactor import AsyncioConnection as Connexion

    debut, derniere_erreur = time.time(), None
    while time.time() - debut < attente_max:
        try:
            cluster = Cluster(config.CASSANDRA_HOTES, connection_class=Connexion,
                              connect_timeout=10)
            session = cluster.connect(keyspace)
            session.default_timeout = 60
            return session
        except Exception as e:             # nœud encore en démarrage
            derniere_erreur = e
            time.sleep(5)
    raise RuntimeError(f"Cassandra injoignable : {derniere_erreur}")


def executer_script(session, chemin) -> list:
    """Exécute un fichier .cql (instructions séparées par ';', commentaires ignorés)."""
    texte = open(chemin, encoding="utf-8").read()
    texte = re.sub(r"--[^\n]*", "", texte)
    # les lots BEGIN ... APPLY BATCH contiennent des ';' internes : on les protège
    lots = re.findall(r"BEGIN (?:UNLOGGED )?BATCH.*?APPLY BATCH;", texte, flags=re.S | re.I)
    for i, b in enumerate(lots):
        texte = texte.replace(b, f"__LOT_{i}__;")
    resultats = []
    for instr in (s.strip() for s in texte.split(";")):
        if not instr:
            continue
        m = re.fullmatch(r"__LOT_(\d+)__", instr)
        if m:
            instr = lots[int(m.group(1))].rstrip(";")
        if instr.upper().startswith("USE "):
            session.set_keyspace(instr.split()[1])
            continue
        resultats.append(session.execute(instr))
    return resultats


# ---------------------------------------------------------------------------
# Chargement en masse
# ---------------------------------------------------------------------------
def _executer_par_paquets(session, generateur, taille=4000, concurrence=128, total=None,
                          libelle="lignes"):
    from cassandra.concurrent import execute_concurrent

    paquet, n, t0 = [], 0, time.time()
    for item in generateur:
        paquet.append(item)
        if len(paquet) >= taille:
            execute_concurrent(session, paquet, concurrency=concurrence, raise_on_first_error=True)
            n += len(paquet)
            paquet = []
            if total:
                print(f"\r  {n:>9,} / {total:,} {libelle} ({time.time() - t0:5.0f} s)".replace(",", " "),
                      end="")
    if paquet:
        execute_concurrent(session, paquet, concurrency=concurrence, raise_on_first_error=True)
        n += len(paquet)
    print(f"\r  {n:>9,} {libelle} en {time.time() - t0:.0f} s".replace(",", " ") + " " * 20)
    return n


def charger_mesures(session, mesures: pd.DataFrame) -> int:
    """Q1 : une partition (compteur, jour) = un lot UNLOGGED mono-partition de 48 lignes.

    Un lot qui ne touche qu'une partition est appliqué en une seule écriture côté
    serveur : c'est le seul cas où les lots améliorent les performances.
    """
    from cassandra.query import BatchStatement, BatchType

    insert = session.prepare("INSERT INTO mesures_par_compteur_jour "
                             "(id_compteur, jour, horodatage, kwh, tension) VALUES (?, ?, ?, ?, ?)")
    df = mesures.sort_values(["id_compteur", "horodatage"], kind="stable")
    ids = df["id_compteur"].astype(str).to_numpy()
    ts = df["horodatage"].dt.to_pydatetime()
    jours = df["horodatage"].dt.date.to_numpy()
    kwh = df["kwh"].astype(float).to_numpy()
    tension = df["tension"].astype(float).to_numpy()
    cle = pd.factorize(pd.Series(ids) + "|" + pd.Series(jours).astype(str))[0]
    coupures = np.flatnonzero(np.diff(cle)) + 1
    bornes = np.r_[0, coupures, len(df)]

    def lots():
        for a, b in zip(bornes[:-1], bornes[1:]):
            lot = BatchStatement(batch_type=BatchType.UNLOGGED)
            for i in range(a, b):
                lot.add(insert, (ids[i], jours[i], ts[i], kwh[i], tension[i]))
            yield lot, None

    print(f"Chargement de {len(df):,} mesures dans {len(bornes) - 1:,} partitions".replace(",", " "))
    _executer_par_paquets(session, lots(), total=len(bornes) - 1, libelle="partitions")
    return len(df)


def charger_conso_journaliere(session, mesures: pd.DataFrame, compteurs: pd.DataFrame) -> int:
    """Q4 : agrégats journaliers par client, calculés à l'ingestion."""
    d = mesures.assign(jour=mesures.horodatage.dt.date,
                       hc=(mesures.horodatage.dt.hour >= config.HEURE_DEBUT_HC) |
                          (mesures.horodatage.dt.hour < config.HEURE_FIN_HC))
    d["kwh_pos"] = d.kwh.clip(lower=0)
    agg = d.groupby(["id_compteur", "jour"], observed=True).agg(
        kwh_total=("kwh_pos", "sum"), nb_mesures=("kwh", "size")).reset_index()
    hc = d[d.hc].groupby(["id_compteur", "jour"], observed=True)["kwh_pos"].sum().rename("kwh_hc")
    agg = agg.join(hc, on=["id_compteur", "jour"]).fillna({"kwh_hc": 0.0})
    agg["kwh_hp"] = agg.kwh_total - agg.kwh_hc
    agg["code_client"] = agg.id_compteur.astype(str).map(
        compteurs.set_index("id_compteur")["code_client"])
    agg["mois"] = pd.to_datetime(agg.jour).dt.strftime("%Y-%m")
    insert = session.prepare("INSERT INTO conso_journaliere_par_client (code_client, mois, jour, "
                             "kwh_total, kwh_hp, kwh_hc, nb_mesures) VALUES (?, ?, ?, ?, ?, ?, ?)")
    lignes = ((insert, (r.code_client, r.mois, r.jour, round(r.kwh_total, 4), round(r.kwh_hp, 4),
                        round(r.kwh_hc, 4), int(r.nb_mesures))) for r in agg.itertuples())
    return _executer_par_paquets(session, lignes, total=len(agg), libelle="jours-clients")


def charger_compteurs_par_zone(session, compteurs, clients, zones, types_client) -> int:
    d = (compteurs.merge(clients[["code_client", "nom_client", "code_segment"]], on="code_client")
         .merge(types_client, on="code_segment")
         .merge(zones[["code_zone", "quartier", "commune"]], on="code_zone"))
    insert = session.prepare("INSERT INTO compteurs_par_zone (code_zone, type_client, id_compteur, "
                             "code_client, nom_client, modele, statut, quartier, commune) "
                             "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)")
    lignes = ((insert, (r.code_zone, r.segment, r.id_compteur, r.code_client, r.nom_client, r.modele,
                        r.statut, r.quartier, r.commune)) for r in d.itertuples())
    return _executer_par_paquets(session, lignes, libelle="compteurs")


def charger_coupures(session, coupures: pd.DataFrame, zones: pd.DataFrame) -> int:
    d = coupures.merge(zones[["code_zone", "quartier", "code_region"]], on="code_zone")
    insert = session.prepare("INSERT INTO coupures_par_region_jour (code_region, jour, heure_debut, "
                             "id_coupure, heure_fin, code_zone, quartier, duree_minutes, "
                             "nb_clients_impactes, cause) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)")
    lignes = ((insert, (r.code_region, r.debut.date(), r.debut.to_pydatetime(), r.id_coupure,
                        r.fin.to_pydatetime(), r.code_zone, r.quartier, int(r.duree_minutes),
                        int(r.nb_clients_impactes), r.cause)) for r in d.itertuples())
    return _executer_par_paquets(session, lignes, libelle="coupures")


# ---------------------------------------------------------------------------
# Requêtes Q1 à Q4 (résultats sous forme de DataFrame)
# ---------------------------------------------------------------------------
def _df(rows):
    return pd.DataFrame(list(rows))


def q1_courbe_de_charge(session, id_compteur: str, jour: date) -> pd.DataFrame:
    return _df(session.execute(
        "SELECT horodatage, kwh, tension FROM mesures_par_compteur_jour "
        "WHERE id_compteur = %s AND jour = %s", (id_compteur, jour)))


def q2_compteurs_zone(session, code_zone: str) -> pd.DataFrame:
    return _df(session.execute(
        "SELECT id_compteur, type_client, nom_client, modele, statut FROM compteurs_par_zone "
        "WHERE code_zone = %s", (code_zone,)))


def q3_coupures_region_jour(session, code_region: str, jour: date) -> pd.DataFrame:
    return _df(session.execute(
        "SELECT heure_debut, heure_fin, quartier, duree_minutes, nb_clients_impactes, cause "
        "FROM coupures_par_region_jour WHERE code_region = %s AND jour = %s", (code_region, jour)))


def q4_conso_client_mois(session, code_client: str, mois: str) -> pd.DataFrame:
    return _df(session.execute(
        "SELECT jour, kwh_total, kwh_hp, kwh_hc, nb_mesures FROM conso_journaliere_par_client "
        "WHERE code_client = %s AND mois = %s", (code_client, mois)))


def trace_requete(session, cql: str, params) -> dict:
    """Exécute une requête avec traçage : nombre de partitions/SSTables lues, latence."""
    rs = session.execute(cql, params, trace=True)
    trace = rs.get_query_trace()
    return {"lignes": len(list(rs)), "duree_ms": trace.duration.total_seconds() * 1000,
            "evenements": [e.description for e in trace.events]}


# ---------------------------------------------------------------------------
# Extraction pour l'ETL : on réutilise le modèle de requêtes (Q1 et Q3)
# ---------------------------------------------------------------------------
class SourceCassandra:
    nom = "cassandra"

    def __init__(self, session):
        self.session = session
        self.sel_mesures = session.prepare(
            "SELECT id_compteur, horodatage, kwh, tension FROM mesures_par_compteur_jour "
            "WHERE id_compteur = ? AND jour = ?")
        self.sel_coupures = session.prepare(
            "SELECT id_coupure, heure_debut, heure_fin, code_zone, duree_minutes, "
            "nb_clients_impactes, cause FROM coupures_par_region_jour "
            "WHERE code_region = ? AND jour = ?")

    def _lire(self, requete, cles) -> list:
        from cassandra.concurrent import execute_concurrent_with_args

        lignes = []
        for i in range(0, len(cles), 20000):
            res = execute_concurrent_with_args(self.session, requete, cles[i:i + 20000],
                                               concurrency=128, raise_on_first_error=True)
            for ok, rs in res:
                lignes.extend(rs)
        return lignes

    def mesures(self, compteurs: list[str], jours: list[date]) -> pd.DataFrame:
        cles = [(c, j) for c in compteurs for j in jours]
        d = pd.DataFrame(self._lire(self.sel_mesures, cles),
                         columns=["id_compteur", "horodatage", "kwh", "tension"])
        return d

    def coupures(self, regions: list[str], jours: list[date]) -> pd.DataFrame:
        cles = [(r, j) for r in regions for j in jours]
        d = pd.DataFrame(self._lire(self.sel_coupures, cles),
                         columns=["id_coupure", "debut", "fin", "code_zone", "duree_minutes",
                                  "nb_clients_impactes", "cause"])
        return d
