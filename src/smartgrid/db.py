"""Accès à PostgreSQL : exécution de scripts SQL, requêtes vers pandas, chargement COPY.

Deux moteurs interchangeables :
  * « psycopg2 » (par défaut, utilisé sur Colab et sous Docker) ;
  * « psql » (repli sans dépendance Python : passe par l'outil en ligne de commande).
"""
from __future__ import annotations

import io
import os
import re
import subprocess
import time

import pandas as pd

from . import config

MOTEUR = os.environ.get("SMARTGRID_DB_MOTEUR", "psycopg2")


def _env_psql():
    e = os.environ.copy()
    e.update(PGHOST=config.PG["host"], PGPORT=str(config.PG["port"]), PGUSER=config.PG["user"],
             PGPASSWORD=config.PG["password"], PGDATABASE=config.PG["dbname"])
    return e


class Base:
    """Petite façade : la même API quel que soit le moteur."""

    def __init__(self):
        self.moteur = MOTEUR
        if self.moteur == "psycopg2":
            import psycopg2
            self.cnx = psycopg2.connect(**config.PG)
            self.cnx.autocommit = True

    # -- exécution -------------------------------------------------------------
    def executer(self, sql: str, params=None):
        if self.moteur == "psycopg2":
            with self.cnx.cursor() as cur:
                cur.execute(sql, params)
        else:
            if params:
                raise NotImplementedError("paramètres non gérés en mode psql")
            r = subprocess.run(["psql", "-v", "ON_ERROR_STOP=1", "-q", "-X"], input=sql, text=True,
                               capture_output=True, env=_env_psql())
            if r.returncode:
                raise RuntimeError(r.stderr)

    def executer_fichier(self, chemin) -> float:
        """Exécute un script SQL complet et renvoie sa durée en secondes."""
        t = time.perf_counter()
        self.executer(open(chemin, encoding="utf-8").read())
        return time.perf_counter() - t

    def df(self, sql: str, params=None) -> pd.DataFrame:
        if self.moteur == "psycopg2":
            with self.cnx.cursor() as cur:
                cur.execute(sql, params)
                if cur.description is None:
                    return pd.DataFrame()
                cols = [c.name for c in cur.description]
                return pd.DataFrame(cur.fetchall(), columns=cols)
        sql = sql.strip().rstrip(";")
        r = subprocess.run(["psql", "-X", "-q", "-v", "ON_ERROR_STOP=1", "-c",
                            f"COPY ({sql}) TO STDOUT WITH CSV HEADER"],
                           text=True, capture_output=True, env=_env_psql())
        if r.returncode:
            raise RuntimeError(r.stderr)
        if not r.stdout.strip():
            return pd.DataFrame()
        d = pd.read_csv(io.StringIO(r.stdout))
        for c in d.columns:                       # booléens PostgreSQL 't' / 'f'
            if (not pd.api.types.is_numeric_dtype(d[c]) and d[c].notna().any()
                    and set(d[c].dropna().astype(str).unique()) <= {"t", "f"}):
                d[c] = d[c].map({"t": True, "f": False})
        return d

    def valeur(self, sql: str, params=None):
        d = self.df(sql, params)
        return None if d.empty else d.iat[0, 0]

    # -- chargement en masse -----------------------------------------------------
    def copier(self, df: pd.DataFrame, table: str, colonnes: list[str] | None = None):
        """Charge un DataFrame dans une table via COPY (le plus rapide sous PostgreSQL)."""
        colonnes = colonnes or list(df.columns)
        tampon = io.StringIO()
        df[colonnes].to_csv(tampon, index=False, header=False, na_rep="\\N")
        tampon.seek(0)
        cols = ", ".join(colonnes)
        ordre = f"COPY {table} ({cols}) FROM STDIN WITH (FORMAT csv, NULL '\\N')"
        if self.moteur == "psycopg2":
            with self.cnx.cursor() as cur:
                cur.copy_expert(ordre, tampon)
        else:
            r = subprocess.run(["psql", "-X", "-q", "-v", "ON_ERROR_STOP=1", "-c", ordre],
                               input=tampon.getvalue(), text=True, capture_output=True,
                               env=_env_psql())
            if r.returncode:
                raise RuntimeError(r.stderr)

    def expliquer(self, sql: str) -> tuple[float, str]:
        """EXPLAIN ANALYZE : renvoie (temps d'exécution en ms, plan)."""
        plan = self.df("EXPLAIN (ANALYZE, BUFFERS) " + sql.strip().rstrip(";")) \
            if self.moteur == "psycopg2" else self._expliquer_psql(sql)
        texte = "\n".join(plan.iloc[:, 0].astype(str))
        ms = float(re.search(r"Execution Time: ([\d.]+) ms", texte).group(1))
        return ms, texte

    def _expliquer_psql(self, sql):
        r = subprocess.run(["psql", "-X", "-q", "-A", "-t", "-c",
                            "EXPLAIN (ANALYZE, BUFFERS) " + sql.strip().rstrip(";")],
                           text=True, capture_output=True, env=_env_psql())
        if r.returncode:
            raise RuntimeError(r.stderr)
        return pd.DataFrame({"plan": r.stdout.splitlines()})

    def fermer(self):
        if self.moteur == "psycopg2":
            self.cnx.close()
