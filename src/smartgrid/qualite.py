"""Contrôles qualité de l'ETL, rapport qualité automatique et rafraîchissement des datamarts."""
from __future__ import annotations

import html
from datetime import datetime

import pandas as pd

from . import config

MV_ORDRE = [
    "dm_commercial.mv_conso_mensuelle", "dm_commercial.mv_profil_horaire",
    "dm_commercial.mv_conso_meteo_jour", "dm_technique.mv_qualite_service_zone",
    "dm_technique.mv_conso_journaliere_compteur", "dm_technique.mv_conso_hebdo_compteur",
    "dm_technique.mv_compteurs_suspects",
]


def rafraichir_datamarts(base):
    if base.valeur("SELECT to_regclass('dm_commercial.mv_conso_mensuelle') IS NULL"):
        base.executer_fichier(config.SQL / "04_datamarts.sql")
    else:
        for mv in MV_ORDRE:
            base.executer(f"REFRESH MATERIALIZED VIEW {mv}")
    base.executer("ANALYZE")


def _statut(valeur, ok, alerte, sens="max"):
    """sens='max' : la valeur doit rester sous les seuils ; 'min' : au-dessus."""
    if sens == "max":
        return "OK" if valeur <= ok else ("ALERTE" if valeur <= alerte else "KO")
    return "OK" if valeur >= ok else ("ALERTE" if valeur >= alerte else "KO")


def controler_et_rapporter(base, id_lot: int, s: dict) -> str:
    att = max(s["attendues"], 1)
    ext = max(s["extraites"], 1)
    charge_sql = int(base.valeur(f"SELECT count(*) FROM dw.fait_consommation WHERE id_lot = {id_lot}"))
    sans_meteo = int(base.valeur(f"SELECT count(*) FROM dw.fait_consommation "
                                 f"WHERE id_lot = {id_lot} AND id_meteo IS NULL"))
    silencieux = base.df(f"""
        SELECT c.id_compteur FROM dw.dim_compteur c
        WHERE c.est_courant AND c.date_pose <= '{s['periode'][1]}'
          AND NOT EXISTS (SELECT 1 FROM staging.stg_mesures m WHERE m.id_compteur = c.id_compteur)""")
    ecart_kwh = abs(s["kwh_source"] - s["kwh_cible"])
    taux_manq = 100 * s["manquantes"] / att
    taux_rej = 100 * (s["negatives"] + s["aberrantes"]) / ext
    taux_dup = 100 * s["doublons"] / ext

    controles = [
        ("Volume : lignes chargées = grille attendue", charge_sql, f"= {s['attendues']}",
         "OK" if charge_sql == s["attendues"] else "KO",
         f"{s['extraites']:,} extraites -> {s['rejetees']:,} rejetées -> "
         f"{s['imputees']:,} imputées -> {charge_sql:,} chargées"),
        ("Somme de contrôle kWh (source retenue vs cible non imputée)", round(ecart_kwh, 4),
         "écart < 0,01 kWh", "OK" if ecart_kwh < 0.01 else "KO",
         f"source {s['kwh_source']:,.2f} kWh / cible {s['kwh_cible']:,.2f} kWh"),
        ("Taux de valeurs manquantes (%)", round(taux_manq, 3), "OK < 1 %, ALERTE < 5 %",
         _statut(taux_manq, 1, 5), f"{s['manquantes']:,} demi-heures absentes de la source"),
        ("Taux de valeurs rejetées (négatives + aberrantes) (%)", round(taux_rej, 4),
         "OK < 0,1 %, ALERTE < 0,5 %", _statut(taux_rej, 0.1, 0.5),
         f"{s['negatives']} négatives, {s['aberrantes']} aberrantes (voir etl.rejets)"),
        ("Taux de doublons (%)", round(taux_dup, 4), "OK < 0,1 %", _statut(taux_dup, 0.1, 1),
         f"{s['doublons']} doublons éliminés"),
        ("Part des valeurs imputées (%)", round(100 * s["imputees"] / att, 3),
         "OK < 2 %, ALERTE < 5 %", _statut(100 * s["imputees"] / att, 2, 5),
         f"{s['imputees_interp']:,} par interpolation, {s['imputees_profil']:,} par profil"),
        ("Faits sans météo rattachée", sans_meteo, "= 0", "OK" if sans_meteo == 0 else "KO", ""),
        ("Incidents : chargés / extraits", s["incidents"], f"= {s['incidents_source']}",
         "OK" if s["incidents"] == s["incidents_source"] else "ALERTE",
         "un écart signale un incident déjà chargé par un lot précédent"),
        ("Compteurs silencieux sur la période", len(silencieux), "= 0",
         "OK" if silencieux.empty else "ALERTE", ", ".join(silencieux.id_compteur.head(10))),
    ]
    df = pd.DataFrame(controles, columns=["controle", "valeur", "seuil", "resultat", "detail"])
    df["detail"] = df["detail"].str.replace(",", " ")
    base.copier(df.assign(id_lot=id_lot), "etl.controle_qualite",
                ["id_lot", "controle", "valeur", "seuil", "resultat", "detail"])
    return _rapport_html(id_lot, s, df)


def _rapport_html(id_lot, s, controles: pd.DataFrame) -> str:
    dossier = config.SORTIES / "qualite"
    dossier.mkdir(parents=True, exist_ok=True)
    couleur = {"OK": "#1a7f37", "ALERTE": "#b26b00", "KO": "#c62828"}
    lignes = "".join(
        f"<tr><td>{html.escape(r.controle)}</td><td class=n>{r.valeur}</td>"
        f"<td>{html.escape(r.seuil)}</td><td><b style='color:{couleur[r.resultat]}'>"
        f"{r.resultat}</b></td><td>{html.escape(str(r.detail))}</td></tr>"
        for r in controles.itertuples())
    pm = pd.DataFrame(s["par_mois"])
    pm["rejetées"] = pm.doublons + pm.negatives + pm.aberrantes
    pm["imputées"] = pm.imputees_interp + pm.imputees_profil
    pm["% manquant"] = (100 * pm.manquantes / pm.attendues).round(2)
    pm = pm[["mois", "source", "extraites", "rejetées", "manquantes", "% manquant", "imputées",
             "chargees"]].rename(columns={"chargees": "chargées"})
    synthese = {k: v for k, v in controles.resultat.value_counts().items()}
    contenu = f"""<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8">
<title>Rapport qualité - lot {id_lot}</title><style>
body{{font-family:system-ui,Segoe UI,Arial;margin:32px;color:#222;max-width:1100px}}
h1{{font-size:22px}} table{{border-collapse:collapse;width:100%;margin:12px 0 28px;font-size:13px}}
th,td{{border:1px solid #ddd;padding:6px 8px;text-align:left}} th{{background:#f3f5f7}}
td.n{{text-align:right}} .badge{{display:inline-block;padding:4px 10px;border-radius:12px;margin-right:6px;
color:#fff;font-weight:600}}</style></head><body>
<h1>SmartGrid Analytics – Rapport qualité du lot ETL n° {id_lot}</h1>
<p>Période chargée : <b>{s['periode'][0]} → {s['periode'][1]}</b> · généré le
{datetime.now():%d/%m/%Y à %H:%M}</p>
<p>{''.join(f"<span class=badge style='background:{couleur[k]}'>{k} : {v}</span>" for k, v in synthese.items())}</p>
<h2>Contrôles</h2><table><tr><th>Contrôle</th><th>Valeur</th><th>Seuil</th><th>Résultat</th>
<th>Détail</th></tr>{lignes}</table>
<h2>Détail par mois</h2>{pm.to_html(index=False, border=0)}
<p style="color:#666;font-size:12px">Règles : doublons éliminés (1re occurrence conservée) ;
kWh négatifs et valeurs &gt; {config.FACTEUR_ABERRANT:g} × médiane locale (fenêtre 3 h) rejetés et tracés
dans <code>etl.rejets</code> ; trous ≤ {config.TROU_MAX_INTERPOLATION} demi-heures interpolés
linéairement, trous plus longs remplacés par le profil moyen du compteur (même demi-heure, même
type de jour) ; toute valeur reconstituée est marquée <code>est_impute = true</code>.</p>
</body></html>"""
    chemin = dossier / f"rapport_qualite_lot_{id_lot:02d}.html"
    chemin.write_text(contenu, encoding="utf-8")
    return str(chemin)
