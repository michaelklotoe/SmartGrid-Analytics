"""Partie D - exécution des requêtes OLAP, mesure des performances, évaluation de la détection."""
from __future__ import annotations

import statistics

import pandas as pd

from . import config

FICHIERS = {
    1: "q1_rollup_region_zone_mois.sql",
    2: "q2_cube_segment_tranche.sql",
    3: "q3_correlation_temperature.sql",
    4: "q4_rank_zones_coupures.sql",
    5: "q5_detection_anomalies.sql",
}


def sql_de(nom: str) -> str:
    return (config.SQL / "olap" / nom).read_text(encoding="utf-8")


def executer(base, numero: int) -> pd.DataFrame:
    return base.df(sql_de(FICHIERS[numero]))


def mesurer(base, sql: str, repetitions: int = 5) -> tuple[float, str]:
    """Temps médian (ms) de plusieurs EXPLAIN ANALYZE ; la 1re exécution chauffe le cache."""
    base.expliquer(sql)
    temps, plan = [], ""
    for _ in range(repetitions):
        ms, plan = base.expliquer(sql)
        temps.append(ms)
    return statistics.median(temps), plan


def benchmark(base, repetitions: int = 5) -> tuple[pd.DataFrame, dict]:
    cas = {
        "Requête 1 sur la table de faits": sql_de("q1_rollup_region_zone_mois.sql"),
        "Requête 1 sur la vue matérialisée": sql_de("q1_rollup_vue_materialisee.sql"),
        "Un mois (élagage de partitions)":
            "SELECT sum(kwh) FROM dw.fait_consommation WHERE id_date BETWEEN 20250301 AND 20250331",
        "Toute la table (24 partitions)": "SELECT sum(kwh) FROM dw.fait_consommation",
        "Courbe de charge 1 jour (index)":
            "SELECT f.id_temps, f.kwh FROM dw.fait_consommation f JOIN dw.dim_compteur c "
            "USING (sk_compteur) WHERE c.id_compteur = 'CPT-00001' AND f.id_date = 20250315",
    }
    lignes, plans = [], {}
    for nom, sql in cas.items():
        ms, plan = mesurer(base, sql, repetitions)
        lignes.append({"requete": nom, "ms": round(ms, 2)})
        plans[nom] = plan
    # même requête « courbe de charge » sans index (parcours séquentiel forcé)
    sql = cas["Courbe de charge 1 jour (index)"]
    if base.moteur == "psycopg2":
        base.executer("SET enable_indexscan = off; SET enable_bitmapscan = off;")
        ms, plan = mesurer(base, sql, repetitions)
        base.executer("RESET enable_indexscan; RESET enable_bitmapscan;")
    else:   # mode psql : chaque appel ouvre une session, on passe les options par PGOPTIONS
        import os
        os.environ["PGOPTIONS"] = "-c enable_indexscan=off -c enable_bitmapscan=off"
        try:
            ms, plan = mesurer(base, sql, repetitions)
        finally:
            del os.environ["PGOPTIONS"]
    lignes.append({"requete": "Courbe de charge 1 jour (sans index)", "ms": round(ms, 2)})
    plans["Courbe de charge 1 jour (sans index)"] = plan
    return pd.DataFrame(lignes), plans


def evaluer_detection(base) -> tuple[pd.DataFrame, dict]:
    """Compare les compteurs détectés (requête 5) à la vérité terrain de la simulation."""
    det = base.df("SELECT id_compteur, anomalie_en_cours, premiere_alerte, nb_semaines_alerte "
                  "FROM dm_technique.mv_compteurs_suspects")
    vt = pd.read_csv(config.SOURCES / "verite_terrain_anomalies.csv")
    m = vt.merge(det, on="id_compteur", how="outer", indicator=True)
    m["type_anomalie"] = m["type_anomalie"].fillna("aucune (faux positif)")
    m["detecte"] = m["_merge"] != "left_only"
    vraies = m.type_anomalie.isin(["fraude", "panne"])
    en_cours = m.anomalie_en_cours.fillna(False).astype(bool)
    fraude = m.type_anomalie == "fraude"
    stats = {
        "anomalies_reelles (fraude + panne)": int(vraies.sum()),
        "compteurs_detectes": int(m.detecte.sum()),
        "rappel_pct": round(100 * (vraies & m.detecte).sum() / max(vraies.sum(), 1), 1),
        "precision_pct": round(100 * (vraies & m.detecte).sum() / max(m.detecte.sum(), 1), 1),
        "fraudes_en_cours_detectees": f"{int((fraude & en_cours).sum())} / {int(fraude.sum())}",
        "precision_filtre_en_cours_pct": round(100 * (fraude & en_cours).sum() / max(en_cours.sum(), 1), 1),
    }
    return m.drop(columns="_merge"), stats
