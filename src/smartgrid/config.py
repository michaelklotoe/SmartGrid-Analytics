"""Paramètres centraux du projet SmartGrid Analytics.

Toutes les valeurs peuvent être surchargées par des variables d'environnement,
ce qui permet d'utiliser le même code sur Google Colab, sous Docker ou en local.
"""
import os
from pathlib import Path

# --- Chemins -----------------------------------------------------------------
RACINE = Path(os.environ.get("SMARTGRID_RACINE", Path(__file__).resolve().parents[2]))
DATA = RACINE / "data"
REFERENTIELS = DATA / "referentiels"      # CSV clients, compteurs, zones, tarifs, météo
SOURCES = DATA / "sources"                 # archives de mesures, événements
SORTIES = RACINE / "sorties"               # rapports qualité, figures, exports
SQL = RACINE / "sql"
CQL = RACINE / "cql"

# --- Paramètres de simulation (option B) -------------------------------------
GRAINE = int(os.environ.get("SMARTGRID_GRAINE", 2025))
N_COMPTEURS = int(os.environ.get("SMARTGRID_N_COMPTEURS", 500))
DATE_DEBUT = os.environ.get("SMARTGRID_DATE_DEBUT", "2024-01-01")   # année N-1
DATE_FIN = os.environ.get("SMARTGRID_DATE_FIN", "2025-12-31")       # année N
# Les mesures antérieures à cette date sont fournies par l'archive de l'ancien
# système (CSV) ; à partir de cette date elles sont dans Cassandra.
DEBUT_CASSANDRA = os.environ.get("SMARTGRID_DEBUT_CASSANDRA", "2025-01-01")

# --- Connexions ----------------------------------------------------------------
PG = {
    "host": os.environ.get("PGHOST", "localhost"),
    "port": int(os.environ.get("PGPORT", 5432)),
    "user": os.environ.get("PGUSER", "postgres"),
    "password": os.environ.get("PGPASSWORD", "postgres"),
    "dbname": os.environ.get("PGDATABASE", "smartgrid"),
}
CASSANDRA_HOTES = os.environ.get("CASSANDRA_HOTES", "127.0.0.1").split(",")
CASSANDRA_KEYSPACE = os.environ.get("CASSANDRA_KEYSPACE", "smartgrid")
REDIS_HOTE = os.environ.get("REDIS_HOTE", "localhost")
REDIS_PORT = int(os.environ.get("REDIS_PORT", 6379))

# --- Règles métier -----------------------------------------------------------
# Heures creuses : 22h00 -> 06h00 (demi-heures 44..47 et 0..11)
HEURE_DEBUT_HC = 22
HEURE_FIN_HC = 6
SEUIL_CHUTE_ANOMALIE = 0.70          # chute hebdomadaire > 70 % (requête OLAP 5)
TROU_MAX_INTERPOLATION = 4           # trous <= 2 h : interpolation linéaire
FACTEUR_ABERRANT = 6.0               # valeur > 6 x médiane locale (fenêtre 3 h) => aberrante


def assurer_dossiers():
    for d in (DATA, REFERENTIELS, SOURCES, SORTIES):
        d.mkdir(parents=True, exist_ok=True)
