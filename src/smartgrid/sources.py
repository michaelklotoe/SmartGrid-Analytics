"""Sources de l'ETL.

* Les mesures de l'année N-1 viennent de l'archive CSV de l'ancien système.
* Les mesures de l'année N viennent de Cassandra (base opérationnelle).
* Les référentiels (clients, compteurs, zones, tarifs, météo) viennent des CSV.

`SourceFichiers` lit le flux 2025 directement dans le CSV d'origine : c'est un mode
de secours qui permet de dérouler l'entrepôt et la BI si Cassandra ne démarre pas.
"""
from __future__ import annotations

from datetime import date

import pandas as pd

from . import config


class SourceArchiveCSV:
    """Archive de l'ancien système d'information (mesures antérieures à Cassandra)."""
    nom = "archive_csv"

    def __init__(self):
        self._cache = None

    def _charger(self):
        if self._cache is None:
            d = pd.read_csv(config.SOURCES / "archive_mesures_2024.csv",
                            dtype={"id_compteur": "category", "kwh": "float64",
                                   "tension": "float32"}, parse_dates=["horodatage"])
            d["jour"] = d.horodatage.dt.normalize()
            self._cache = d
        return self._cache

    def mesures(self, compteurs: list[str], jours: list[date]) -> pd.DataFrame:
        d = self._charger()
        j = pd.to_datetime(pd.Series(jours))
        sel = d[(d.jour >= j.min()) & (d.jour <= j.max())]
        return sel.drop(columns="jour").reset_index(drop=True)

    def coupures(self, regions, jours) -> pd.DataFrame:
        return _coupures_csv(jours)


class SourceFichiers(SourceArchiveCSV):
    """Mode secours : le flux 2025 est lu dans le CSV au lieu de Cassandra."""
    nom = "fichier_flux"

    def _charger(self):
        if self._cache is None:
            d = pd.read_csv(config.SOURCES / "flux_compteurs_2025.csv",
                            dtype={"id_compteur": "category", "kwh": "float64",
                                   "tension": "float32"}, parse_dates=["horodatage"])
            d["jour"] = d.horodatage.dt.normalize()
            self._cache = d
        return self._cache


def _coupures_csv(jours):
    c = pd.read_csv(config.SOURCES / "coupures.csv", parse_dates=["debut", "fin"])
    j = pd.to_datetime(pd.Series(jours))
    return c[(c.debut >= j.min()) & (c.debut < j.max() + pd.Timedelta(days=1))].reset_index(drop=True)


class SourceMesures:
    """Aiguillage selon la date : archive avant DEBUT_CASSANDRA, base opérationnelle après."""

    def __init__(self, operationnelle):
        self.archive = SourceArchiveCSV()
        self.operationnelle = operationnelle
        self.bascule = pd.Timestamp(config.DEBUT_CASSANDRA).date()

    def pour(self, jour: date):
        return self.archive if jour < self.bascule else self.operationnelle


def lire_referentiels(date_snapshot: str) -> dict[str, pd.DataFrame]:
    r = config.REFERENTIELS
    return {
        "regions": pd.read_csv(r / "regions.csv"),
        "zones": pd.read_csv(r / "zones.csv"),
        "types_client": pd.read_csv(r / "types_client.csv"),
        "clients": pd.read_csv(r / "clients.csv"),
        "compteurs": pd.read_csv(r / f"compteurs_{date_snapshot}.csv"),
        "tarifs": pd.read_csv(r / "tarifs.csv"),
        "jours_feries": pd.read_csv(r / "jours_feries.csv"),
    }


def lire_meteo(debut: date, fin: date) -> pd.DataFrame:
    m = pd.read_csv(config.REFERENTIELS / "meteo_horaire.csv", parse_dates=["date"])
    return m[(m.date >= pd.Timestamp(debut)) & (m.date <= pd.Timestamp(fin))]
