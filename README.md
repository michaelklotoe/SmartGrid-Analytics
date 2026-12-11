# ⚡ SmartGrid Analytics

**Du stockage NoSQL des compteurs intelligents à l'informatique décisionnelle**
IMSP · Master 2 Data Science · *Système informatique et Big Data Analytics*
Groupe : **KLOTOE Michaël** · **SABI KPARE Mohamed**

Chaîne décisionnelle complète pour un distributeur d'électricité au Bénin : 500 compteurs intelligents,
une mesure toutes les 30 minutes sur 24 mois (≈ 17 millions de mesures), de Cassandra et Redis jusqu'aux
tableaux de bord Metabase destinés à la direction.

```
Compteurs ──► Cassandra (mesures, Q1-Q4) ──┐
          └─► Redis (temps réel)           │
CSV clients / tarifs / météo / archive ────┼──► ETL Python ──► staging ──► DW (flocon, partitions, SCD2)
                                           │                                   │
                                           │                    datamarts (vues matérialisées)
                                           │                                   │
                                           └────────────────────► Metabase ──► Décideurs
```

## Rendu

* **Rapport** : [`rapport/Rapport_SmartGrid_Analytics.pdf`](rapport/Rapport_SmartGrid_Analytics.pdf) · **Note de synthèse** : [`rapport/Note_de_synthese_SmartGrid.pdf`](rapport/Note_de_synthese_SmartGrid.pdf)
* **Notebook exécuté** (sorties incluses) : [`notebooks/SmartGrid_Analytics_Colab.ipynb`](notebooks/SmartGrid_Analytics_Colab.ipynb)
* **Export Metabase** : [`livrables/export_metabase/`](livrables/export_metabase/) · **Résultats** (OLAP, KPI, rapports qualité) : [`resultats/`](resultats/)
* Correspondance complète avec le sujet : [`LIVRABLES.md`](LIVRABLES.md)

![Vue stratégique](livrables/export_metabase/1_Vue_strat_gique_Direction_g_n_rale.png)

## Démarrage rapide : Google Colab (recommandé)

1. Ouvrir `notebooks/SmartGrid_Analytics_Colab.ipynb` dans Google Colab
   (*Fichier → Importer un notebook → GitHub*, ou glisser le fichier).
2. *Exécution → Tout exécuter*. Durée : 25 à 35 minutes. Le notebook est autonome : il installe
   PostgreSQL 16, Cassandra 4.1 et Redis, écrit tous les fichiers du projet, génère les données,
   charge les bases, exécute l'ETL et toutes les analyses.
3. Section 7 : Metabase est lancé **dans Colab** avec un **lien public temporaire**, les 3 tableaux de bord sont
   créés automatiquement et l'export Metabase (`export_metabase.zip`) est téléchargé.

Si Cassandra ne peut pas être installé, le notebook bascule automatiquement en **mode secours**
(le flux 2025 est lu dans le CSV) : l'entrepôt, l'ETL et les analyses restent complets.

## Tableaux de bord Metabase

Voir **[`metabase/README.md`](metabase/README.md)** : par défaut dans Colab (lien public) ; variante Docker
sous Ubuntu (`docker compose --profile bi up -d`).

## Installation locale complète (sans Colab)

```bash
docker compose --profile complet up -d          # PostgreSQL, Metabase, Cassandra, Redis
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python3 scripts/executer_pipeline.py            # génération + Cassandra + ETL + OLAP
```

## Organisation du dépôt

| Dossier / fichier | Contenu | Partie |
|---|---|---|
| `notebooks/SmartGrid_Analytics_Colab.ipynb` | Notebook autonome, exécution de bout en bout | toutes |
| `src/smartgrid/generation.py` | Données simulées (option B) : zones du Bénin, profils, météo, anomalies | données |
| `cql/01_schema.cql` · `02_insertions_exemple.cql` · `03_requetes_Q1_Q4.cql` | Modèle Cassandra justifié, insertions, requêtes Q1-Q4 | A |
| `src/smartgrid/cassandra_store.py` | Chargement en masse (lots mono-partition), requêtes, extraction ETL | A |
| `redis/commandes_temps_reel.redis` · `src/smartgrid/redis_temps_reel.py` | Hash, TTL, Sorted Set, INCR/DECR ; journée rejouée | A |
| `sql/00_schemas.sql` … `sql/03_etl_pilotage.sql` | DDL : staging, entrepôt en flocon, partitions mensuelles, SCD2, etl_log | B |
| `docs/schema_dw.png` · `docs/schema_dw.dbml` · `docs/dictionnaire_donnees.md` | Schéma du modèle et dictionnaire de données | B |
| `src/smartgrid/etl.py` · `sql/etl/*.sql` · `src/smartgrid/qualite.py` | ETL incrémental, SCD2 (MERGE), contrôles qualité, rapport HTML | C |
| `sql/04_datamarts.sql` | Datamarts Commercial / Technique (vues matérialisées) | D |
| `sql/olap/q1` … `q6` · `sql/kpi/kpi_2025.sql` | 6 analyses OLAP (ROLLUP, CUBE, CORR, RANK, fenêtres, EXPLAIN) et KPI | D |
| `docs/fiches_kpi.md` | Fiches des 8 KPI (définition, formule, source, fréquence, objectif, seuils) | D |
| `metabase/creer_tableaux_de_bord.py` | Création automatique des 3 tableaux de bord par l'API Metabase | D |
| `docker-compose.yml` | Environnement local (PostgreSQL 16, Metabase, Cassandra 4.1, Redis 7) | — |
| `scripts/construire_notebook.py` | Régénère le notebook à partir des fichiers du dépôt | — |
| `rapport/` | Rapport et note de synthèse (PDF + Word), captures | — |
| `livrables/export_metabase/` | Export Metabase : JSON, sauvegarde, captures, PDF | D |
| `resultats/` | Résultats de l'exécution Colab : OLAP, KPI, rapports qualité, figures | C, D |
| `docs/GUIDE_GITHUB.md` | Publication du dépôt, travail à deux, accès de l'enseignante | — |

## Choix techniques principaux

* **Cassandra** : une table par requête ; `(id_compteur, jour)` borne chaque partition à 48 lignes.
* **Entrepôt** : faits partitionnés par mois (`PARTITION BY RANGE (id_date)`), clés de date `AAAAMMJJ`,
  SCD2 sur le statut du compteur et sur le tarif (révision du 1er juillet 2025).
* **ETL** : incrémental par `etl.etl_log`, chargement des faits par **échange de partition**
  (`ATTACH PARTITION`, 4 à 5 fois plus rapide), somme de contrôle des kWh source/cible, traçabilité des rejets.
* **Datamarts** : vues matérialisées rafraîchies à chaque lot ; Metabase n'interroge jamais les 17 M de lignes.
* **Données simulées déterministes** (graine 2025) : mêmes chiffres à chaque exécution.
