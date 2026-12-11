#!/usr/bin/env python3
"""Exécute toute la chaîne hors notebook (poste local ou serveur).

    python3 scripts/executer_pipeline.py                 # avec Cassandra (docker compose --profile complet)
    python3 scripts/executer_pipeline.py --sans-cassandra
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pandas as pd  # noqa: E402

from smartgrid import config, db, etl, figures, generation, olap, sources  # noqa: E402


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--sans-cassandra", action="store_true")
    p.add_argument("--compteurs", type=int, default=config.N_COMPTEURS)
    a = p.parse_args()

    generation.generer(n_compteurs=a.compteurs)
    if a.sans_cassandra:
        source = sources.SourceFichiers()
    else:
        from smartgrid import cassandra_store as cs
        session = cs.connecter()
        cs.executer_script(session, config.CQL / "01_schema.cql")
        session.set_keyspace(config.CASSANDRA_KEYSPACE)
        ref = sources.lire_referentiels("2025-12-31")
        cs.charger_compteurs_par_zone(session, ref["compteurs"], ref["clients"], ref["zones"],
                                      ref["types_client"])
        coup = pd.read_csv(config.SOURCES / "coupures.csv", parse_dates=["debut", "fin"])
        cs.charger_coupures(session, coup[coup.debut >= config.DEBUT_CASSANDRA], ref["zones"])
        flux = pd.read_csv(config.SOURCES / "flux_compteurs_2025.csv", parse_dates=["horodatage"])
        cs.charger_conso_journaliere(session, flux, ref["compteurs"])
        for _, bloc in flux.groupby(flux.horodatage.dt.to_period("M")):
            cs.charger_mesures(session, bloc)
        source = cs.SourceCassandra(session)

    base = db.Base()
    etl.initialiser_entrepot(base)
    t = etl.ETL(base, source)
    t.executer_lot("2025-11-30", "2025-11-30")
    t.executer_lot("2025-12-31", "2025-12-31")
    t.executer_lot("2025-12-31", "2025-12-31")

    for n in range(1, 6):
        olap.executer(base, n).to_csv(config.SORTIES / f"olap_requete_{n}.csv", index=False)
    perf, _ = olap.benchmark(base)
    print(perf.to_string(index=False))
    print(olap.evaluer_detection(base)[1])
    for f in (figures.conso_mensuelle, figures.profil_horaire, figures.effet_meteo, figures.saidi_zones):
        print("figure :", f(base))


if __name__ == "__main__":
    main()
