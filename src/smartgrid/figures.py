"""Figures d'analyse (matplotlib) utilisées dans le notebook et le rapport."""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from . import config  # noqa: E402

SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600"]       # ordre fixe des catégories
GRIS_N1 = "#9aa5b1"
TEXTE, TEXTE2, GRILLE = "#191919", "#666666", "#e6e6e6"
COULEUR_SEGMENT = dict(zip(["Ménage", "Commerce", "Industrie", "Administration"], SERIES))

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 10, "axes.edgecolor": GRILLE,
    "axes.labelcolor": TEXTE2, "xtick.color": TEXTE2, "ytick.color": TEXTE2,
    "axes.grid": True, "grid.color": GRILLE, "grid.linewidth": 0.8, "axes.axisbelow": True,
    "axes.spines.top": False, "axes.spines.right": False, "axes.titleweight": "bold",
    "axes.titlesize": 12, "axes.titlecolor": TEXTE, "axes.titlelocation": "left",
    "legend.frameon": False, "figure.dpi": 110, "savefig.dpi": 160, "savefig.bbox": "tight",
})


def _sauver(fig, nom):
    d = config.SORTIES / "figures"
    d.mkdir(parents=True, exist_ok=True)
    chemin = d / f"{nom}.png"
    fig.savefig(chemin, facecolor="white")
    return chemin


def profil_horaire(base):
    df = base.df("""SELECT demi_heure, id_temps, segment, sum(kwh) / sum(nb_mesures) AS kwh
                    FROM dm_commercial.mv_profil_horaire
                    WHERE annee = 2025 AND type_jour = 'Jour ouvré'
                    GROUP BY 1, 2, 3 ORDER BY id_temps""")
    fig, axes = plt.subplots(1, 4, figsize=(13, 3.4), sharex=True)
    for ax, (seg, c) in zip(axes, COULEUR_SEGMENT.items()):
        s = df[df.segment == seg].sort_values("id_temps")
        moy = s.kwh.mean()
        ax.axvspan(36, 44, color="#f3f5f7", zorder=0)
        ax.plot(s.id_temps, s.kwh, color=c, lw=2)
        ax.axhline(moy, color=TEXTE2, lw=0.8, ls="--")
        ax.set_title(seg, fontsize=11)
        ax.set_xticks([0, 12, 24, 36, 47], ["0h", "6h", "12h", "18h", "23h30"])
        ax.set_ylim(bottom=0)
    axes[0].set_ylabel("kWh moyen / demi-heure")
    axes[-1].text(40, axes[-1].get_ylim()[1] * 0.95, "pointe\n18h-22h", ha="center", va="top",
                  fontsize=8, color=TEXTE2)
    fig.suptitle("Profil de charge moyen d'un compteur, jours ouvrés 2025 (pointillé : moyenne)",
                 x=0.01, ha="left", fontweight="bold")
    fig.tight_layout()
    return _sauver(fig, "profil_horaire_segments")


def conso_mensuelle(base):
    df = base.df("""SELECT annee, mois, sum(kwh) / 1000 AS mwh FROM dm_commercial.mv_conso_mensuelle
                    GROUP BY 1, 2 ORDER BY 1, 2""")
    p = df.pivot(index="mois", columns="annee", values="mwh")
    fig, ax = plt.subplots(figsize=(9, 3.6))
    mois = ["Jan", "Fév", "Mar", "Avr", "Mai", "Juin", "Juil", "Août", "Sep", "Oct", "Nov", "Déc"]
    ax.plot(p.index, p[2024], color=GRIS_N1, lw=2, marker="o", ms=4, label="2024 (N-1)")
    ax.plot(p.index, p[2025], color=SERIES[0], lw=2, marker="o", ms=4, label="2025 (N)")
    for a, c in ((2024, GRIS_N1), (2025, SERIES[0])):
        ax.annotate(f"{p[a].sum() / 1000:.2f} GWh".replace(".", ","), (12, p.loc[12, a]), xytext=(6, 0),
                    textcoords="offset points", va="center", fontsize=9, color=TEXTE)
    ax.set_xticks(range(1, 13), mois)
    ax.set_ylabel("MWh")
    var = 100 * (p[2025].sum() / p[2024].sum() - 1)
    n_hausse = int((p[2025] > p[2024]).sum())
    debut = "tous les mois" if n_hausse == 12 else f"{n_hausse} mois sur 12"
    ax.set_title(f"La consommation 2025 dépasse 2024 {debut} ({var:+.1f} % sur l'année)".replace(".", ","))
    ax.legend(loc="lower left", ncol=2)
    ax.set_xlim(0.7, 13.2)
    return _sauver(fig, "conso_mensuelle_n_n1")


def effet_meteo(base):
    df = base.df("""SELECT segment, temperature_moy, kwh_par_compteur FROM dm_commercial.mv_conso_meteo_jour
                    WHERE annee = 2025 AND jour_ouvre AND segment IN ('Ménage', 'Commerce')""")
    fig, axes = plt.subplots(1, 2, figsize=(10, 3.6))
    for ax, seg in zip(axes, ["Ménage", "Commerce"]):
        s = df[df.segment == seg].astype({"temperature_moy": float, "kwh_par_compteur": float})
        ax.scatter(s.temperature_moy, s.kwh_par_compteur, s=10, color=COULEUR_SEGMENT[seg],
                   alpha=0.55, edgecolor="white", linewidth=0.4)
        pente = s[["temperature_moy", "kwh_par_compteur"]].cov().iloc[0, 1] / s.temperature_moy.var()
        x = pd.Series([s.temperature_moy.min(), s.temperature_moy.max()])
        ax.plot(x, s.kwh_par_compteur.mean() + pente * (x - s.temperature_moy.mean()),
                color=TEXTE, lw=1.2)
        r = s.temperature_moy.corr(s.kwh_par_compteur)
        ax.set_title(f"{seg} : r = {r:.2f}, {100 * pente / s.kwh_par_compteur.mean():+.1f} % par °C".replace(".", ","),
                     fontsize=11)
        ax.set_xlabel("Température moyenne du jour (°C)")
    axes[0].set_ylabel("kWh par compteur et par jour")
    fig.suptitle("Plus il fait chaud, plus on consomme (ventilation, climatisation)", x=0.01,
                 ha="left", fontweight="bold")
    fig.tight_layout()
    return _sauver(fig, "effet_meteo")


def saidi_zones(base):
    df = base.df("""SELECT zone, region, sum(minutes_clients_coupes)::numeric / max(nb_clients) / 60 AS saidi_h
                    FROM dm_technique.mv_qualite_service_zone WHERE annee = 2025
                    GROUP BY zone, region ORDER BY 3 DESC""")
    df["saidi_h"] = df.saidi_h.astype(float)
    reseau = float(base.valeur("""SELECT sum(minutes_clients_coupes) / 60.0 / (SELECT count(*) FROM dw.dim_client)
                                  FROM dm_technique.mv_qualite_service_zone WHERE annee = 2025"""))
    top = df.head(12).iloc[::-1]
    n_crit = int((df.saidi_h > 2 * reseau).sum())
    fig, ax = plt.subplots(figsize=(9, 4.2))
    couleurs = [SERIES[1] if v > 2 * reseau else GRIS_N1 for v in top.saidi_h]
    ax.barh(top.zone + " (" + top.region + ")", top.saidi_h, color=couleurs, height=0.65)
    ax.axvline(reseau, color=TEXTE, lw=1, ls="--")
    ax.text(reseau, len(top) - 0.4, f" moyenne réseau {reseau:.1f} h".replace(".", ","), fontsize=9,
            color=TEXTE)
    for y, v in enumerate(top.saidi_h):
        ax.text(v + 0.5, y, f"{v:.0f} h", va="center", fontsize=8, color=TEXTE)
    ax.set_xlabel("Heures de coupure par client en 2025 (SAIDI de la zone)")
    ax.grid(axis="y", visible=False)
    ax.set_title(f"{n_crit} zones subissent plus du double de la moyenne des coupures (en orange)")
    return _sauver(fig, "saidi_zones")


def exemple_anomalie(base, id_compteur):
    df = base.df(f"""SELECT debut_semaine, kwh_sem, moy_4s FROM dm_technique.mv_conso_hebdo_compteur
                     WHERE id_compteur = '{id_compteur}' ORDER BY id_semaine""")
    df["debut_semaine"] = pd.to_datetime(df.debut_semaine)
    for c in ("kwh_sem", "moy_4s"):
        df[c] = df[c].astype(float)
    alerte = df[df.kwh_sem < 0.3 * df.moy_4s]
    fig, ax = plt.subplots(figsize=(9, 3.4))
    ax.plot(df.debut_semaine, df.kwh_sem, color=SERIES[0], lw=2, label="kWh de la semaine")
    ax.plot(df.debut_semaine, 0.3 * df.moy_4s, color=TEXTE2, lw=1, ls="--",
            label="seuil = 30 % de la moyenne des 4 semaines précédentes")
    ax.scatter(alerte.debut_semaine, alerte.kwh_sem, color="#ec4647", s=40, zorder=3,
               label="semaine en alerte")
    ax.set_ylabel("kWh / semaine")
    ax.set_ylim(bottom=0)
    ax.legend(loc="center left", bbox_to_anchor=(0.01, 0.55), fontsize=8)
    d0 = alerte.debut_semaine.min()
    ax.set_title(f"Compteur {id_compteur} : chute brutale détectée la semaine du {d0:%d/%m/%Y}")
    return _sauver(fig, f"anomalie_{id_compteur}")


def performance(resultats: pd.DataFrame):
    fig, ax = plt.subplots(figsize=(8, 2.8))
    r = resultats.iloc[::-1]
    ax.barh(r.requete, r.ms, color=[SERIES[0] if "vue" in q else GRIS_N1 for q in r.requete],
            height=0.6)
    for y, v in enumerate(r.ms):
        ax.text(v * 1.05 if v > 0 else 0.1, y, f"{v:,.1f} ms".replace(",", " ").replace(".", ","), va="center",
                fontsize=9, color=TEXTE)
    ax.set_xscale("log")
    ax.set_xlim(left=0.5)
    ax.set_xlabel("Temps d'exécution médian (ms, échelle log)")
    ax.grid(axis="y", visible=False)
    gain = resultats.ms.iloc[0] / resultats.ms.iloc[1]
    ax.set_title(f"La vue matérialisée répond {gain:,.0f} fois plus vite".replace(",", " "))
    return _sauver(fig, "performance_vue_materialisee")
