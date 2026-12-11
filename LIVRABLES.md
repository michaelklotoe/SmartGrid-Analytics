# Livrables du projet SmartGrid Analytics – correspondance avec le sujet

Groupe : KLOTOE Michaël · SABI KPARE Mohamed — Enseignante : Dr Elvire HOUSSOU — Remise : 15 décembre 2026

| Livrable demandé | Fichier(s) dans le dépôt | État |
|---|---|---|
| **A** – Modèle Cassandra justifié (clés de partition et de clustering) | `cql/01_schema.cql` (justifications en commentaire), rapport §4.1 
| **A** – Scripts CQL de création, d'insertion et de requêtes Q1-Q4 | `cql/01_schema.cql`, `cql/02_insertions_exemple.cql`, `cql/03_requetes_Q1_Q4.cql`
| **A** – Script de commandes Redis | `redis/commandes_temps_reel.redis`, `src/smartgrid/redis_temps_reel.py` 
| **A** – Captures des résultats Q1-Q4 | `rapport/captures/capture_cassandra_*.png`, `resultats/cassandra_q1.png`, notebook (sorties)
| **B** – Schéma du modèle en flocon | `docs/schema_dw.png`, `docs/schema_dw.dbml` (dbdiagram.io)
| **B** – Dictionnaire de données | `docs/dictionnaire_donnees.md` 
| **B** – Scripts DDL (partitionnement mensuel, SCD 2) | `sql/00_schemas.sql` … `sql/03_etl_pilotage.sql` 
| **C** – Scripts ETL Python | `src/smartgrid/etl.py`, `sources.py`, `qualite.py`, `sql/etl/10_dimensions.sql`, `sql/etl/20_scd2.sql` 
| **C** – Table `etl_log` | `sql/03_etl_pilotage.sql` ; contenu : notebook section 4 
| **C** – Rapport qualité automatique | `resultats/qualite/rapport_qualite_lot_01.html`, `…_lot_02.html` 
| **D** – Fiches KPI (8 indicateurs) | rapport annexe B, `docs/fiches_kpi.md`, `sql/kpi/kpi_2025.sql`, `resultats/kpi_2025.csv`
| **D** – Requêtes OLAP 1 à 6 | `sql/olap/q1` … `q6`, résultats `resultats/olap_requete_*.csv` 
| **D** – Export Metabase (3 tableaux de bord) | `livrables/export_metabase/` : JSON des tableaux de bord, `metabase_app.dump`, captures PNG, `tableaux_de_bord_SmartGrid.pdf` ; script `metabase/creer_tableaux_de_bord.py` 
| **D** – Note de synthèse décisionnelle (1 page) | `rapport/Note_de_synthese_SmartGrid.pdf` (+ .docx) 
| Rapport écrit (20 pages de corps + annexes A captures et B fiches KPI) | `rapport/Rapport_SmartGrid_Analytics.pdf` (+ .docx)
| Notebook exécutable | `notebooks/SmartGrid_Analytics_Colab.ipynb` (version exécutée sur Colab, sorties incluses)
| Dépôt Git : scripts, docker-compose, README | ce dépôt, `docker-compose.yml`, `README.md`

**Non versionné (trop volumineux pour GitHub, limite 100 Mo)** : la sauvegarde de l'entrepôt
`smartgrid_dw.dump` (≈ 180 Mo) et les données générées (`data/`). Elles se reproduisent à l'identique en
exécutant le notebook (données déterministes, graine 2025).
