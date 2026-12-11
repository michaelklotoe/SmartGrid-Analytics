#!/usr/bin/env python3
"""Construit notebooks/SmartGrid_Analytics_Colab.ipynb à partir des fichiers du dépôt.

Le notebook est AUTONOME : il réécrit lui-même tous les fichiers du projet (%%writefile),
il suffit donc de l'ouvrir dans Google Colab et de faire « Exécution > Tout exécuter ».
Relancer ce script après toute modification d'un fichier source pour garder le notebook
synchronisé avec le dépôt.
"""
import json
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
COLAB = "/content/smartgrid-analytics"

FICHIERS_PROJET = [
    "src/smartgrid/__init__.py", "src/smartgrid/config.py", "src/smartgrid/generation.py",
    "src/smartgrid/db.py", "src/smartgrid/sources.py", "src/smartgrid/cassandra_store.py",
    "src/smartgrid/redis_temps_reel.py", "src/smartgrid/etl.py", "src/smartgrid/qualite.py",
    "src/smartgrid/olap.py", "src/smartgrid/figures.py",
    "cql/01_schema.cql", "cql/02_insertions_exemple.cql", "cql/03_requetes_Q1_Q4.cql",
    "redis/commandes_temps_reel.redis",
    "sql/00_schemas.sql", "sql/01_staging.sql", "sql/02_dw.sql", "sql/03_etl_pilotage.sql",
    "sql/04_datamarts.sql", "sql/etl/10_dimensions.sql", "sql/etl/20_scd2.sql",
    "sql/olap/q1_rollup_region_zone_mois.sql", "sql/olap/q1_rollup_vue_materialisee.sql",
    "sql/olap/q2_cube_segment_tranche.sql", "sql/olap/q3_correlation_temperature.sql",
    "sql/olap/q4_rank_zones_coupures.sql", "sql/olap/q5_detection_anomalies.sql",
    "sql/olap/q6_performance.sql", "sql/kpi/kpi_2025.sql",
    "metabase/creer_tableaux_de_bord.py", "metabase/captures_tableaux_de_bord.py",
]

cellules = []


def md(texte):
    cellules.append({"cell_type": "markdown", "metadata": {}, "source": texte.strip("\n")})


def code(texte, tags=None):
    meta = {"tags": tags} if tags else {}
    cellules.append({"cell_type": "code", "metadata": meta, "execution_count": None,
                     "outputs": [], "source": texte.strip("\n")})


# =============================================================================
md("""
# SmartGrid Analytics
### Du stockage NoSQL des compteurs intelligents à l'informatique décisionnelle

**IMSP · Master 2 Data Science · Système informatique et Big Data Analytics**
**Groupe : KLOTOE Michaël · SABI KPARE Mohamed**

---

Ce notebook déroule **toute la chaîne décisionnelle** du projet, de bout en bout, sur Google Colab :

| Étape | Contenu | Technologies |
|---|---|---|
| 0 | Installation de l'environnement | PostgreSQL 16, Cassandra 4.1, Redis 7 |
| 1 | Données simulées (option B) : 500 compteurs, 24 mois, Bénin | Python, NumPy, pandas |
| 2 | **Partie A** : bases NoSQL opérationnelles (requêtes Q1 à Q4, état temps réel) | Cassandra, Redis |
| 3 | **Partie B** : entrepôt de données en flocon, partitionné, SCD type 2 | PostgreSQL |
| 4 | **Partie C** : ETL incrémental + contrôles qualité + rapport qualité | Python, SQL |
| 5 | **Partie D** : KPI, analyses OLAP, performances, détection des fraudes | SQL OLAP, matplotlib |
| 6 | Export des livrables (sauvegarde de l'entrepôt pour Metabase) | pg_dump |

**Pour exécuter :** menu *Exécution → Tout exécuter* (≈ 25 à 35 minutes, dont ≈ 10 minutes d'installation
et de chargement de Cassandra). Aucune autre manipulation n'est nécessaire.

> Les données sont **simulées** (option B du sujet) mais **déterministes** : la graine fixe garantit
> que chaque exécution produit exactement les mêmes chiffres que ceux du rapport.
""")

md("""
## ⚙️ Paramètres
""")
code("""
N_COMPTEURS = 500              # 500 à 2 000 compteurs (sujet). 500 => ~17 millions de mesures
UTILISER_CASSANDRA = True      # False : mode secours sans Cassandra (le flux 2025 est lu dans le CSV)
LANCER_METABASE_COLAB = True   # lance Metabase dans Colab (lien public temporaire) + export Metabase
""")

# =============================================================================
md("""
## 0. Installation de l'environnement

Colab n'a pas Docker : chaque service est installé directement dans la machine virtuelle.
Le fichier `docker-compose.yml` du dépôt décrit le même environnement pour un poste local.
""")
code("""
%%bash
set -e
export DEBIAN_FRONTEND=noninteractive
echo "== PostgreSQL 16 (dépôt officiel PGDG) et Redis"
apt-get -qq update > /dev/null
apt-get -qq install -y curl ca-certificates gnupg lsb-release > /dev/null
install -d /usr/share/postgresql-common/pgdg
curl -fsSL -o /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc https://www.postgresql.org/media/keys/ACCC4CF8.asc
echo "deb [signed-by=/usr/share/postgresql-common/pgdg/apt.postgresql.org.asc] https://apt.postgresql.org/pub/repos/apt $(lsb_release -cs)-pgdg main" > /etc/apt/sources.list.d/pgdg.list
apt-get -qq update > /dev/null
apt-get -qq install -y postgresql-16 redis-server libev4 libev-dev > /dev/null
service postgresql start > /dev/null
sudo -u postgres psql -q -c "ALTER USER postgres PASSWORD 'postgres';"
sudo -u postgres psql -q -c "CREATE DATABASE smartgrid;" 2>/dev/null || echo "base smartgrid déjà présente"
for p in "shared_buffers='1GB'" "work_mem='64MB'" "maintenance_work_mem='512MB'" "max_wal_size='4GB'"; do
  sudo -u postgres psql -q -c "ALTER SYSTEM SET $p;"
done
service postgresql restart > /dev/null
redis-server --daemonize yes > /dev/null
pip -q install psycopg2-binary cassandra-driver redis SQLAlchemy
psql --version
redis-server --version | cut -d' ' -f1-3
""", tags=["colab"])

code("""
import os, subprocess, time

def sh(commande):
    return subprocess.run(commande, shell=True, check=True, capture_output=True, text=True).stdout

CASSANDRA_OK = False
JAVA11 = "/usr/lib/jvm/java-11-openjdk-amd64"
if UTILISER_CASSANDRA:
    try:
        print("Installation de Java 11 et d'Apache Cassandra 4.1…")
        sh("DEBIAN_FRONTEND=noninteractive apt-get -qq install -y openjdk-11-jre-headless > /dev/null")
        if not os.path.exists("/opt/cassandra"):
            sh("wget -q https://archive.apache.org/dist/cassandra/4.1.7/apache-cassandra-4.1.7-bin.tar.gz "
               "-O /tmp/cassandra.tgz && tar xzf /tmp/cassandra.tgz -C /opt "
               "&& mv /opt/apache-cassandra-4.1.7 /opt/cassandra")
        # -R : autorise le démarrage en root (Colab) ; tas limité à 2 Go
        sh(f"JAVA_HOME={JAVA11} MAX_HEAP_SIZE=2G HEAP_NEWSIZE=400M /opt/cassandra/bin/cassandra -R "
           "> /tmp/cassandra.log 2>&1")
        CASSANDRA_OK = True
        print("Cassandra démarre en arrière-plan (prêt d'ici 1 à 2 minutes).")
    except subprocess.CalledProcessError as e:
        print(" Cassandra n'a pas pu être installé :", e.stderr[-500:])
        print("   => le notebook continue en MODE SECOURS (flux 2025 lu dans le fichier CSV).")
""", tags=["colab"])

# =============================================================================
md(f"""
## Code source du projet

Les cellules ci-dessous écrivent tous les fichiers du dépôt Git dans `{COLAB}`
(modules Python, scripts CQL, Redis, SQL et script Metabase). Ce sont **exactement**
les fichiers du dépôt : le notebook est donc autonome. *(Section repliable dans Colab.)*
""")
code(f"""
import os
for d in ["src/smartgrid", "cql", "redis", "sql/etl", "sql/olap", "sql/kpi", "metabase", "sorties/metabase",
          "data", "sorties", "livrables"]:
    os.makedirs(f"{COLAB}/{{d}}", exist_ok=True)
os.chdir("{COLAB}")
os.environ["SMARTGRID_RACINE"] = "{COLAB}"
""", tags=["colab"])
for f in FICHIERS_PROJET:
    contenu = (RACINE / f).read_text(encoding="utf-8")
    code(f"%%writefile {COLAB}/{f}\n{contenu}", tags=["colab", "source"])

code(f"""
import sys, warnings
sys.path.insert(0, "{COLAB}/src")
warnings.filterwarnings("ignore")
import pandas as pd, numpy as np
from IPython.display import display, HTML, Image
pd.set_option("display.max_columns", 30); pd.set_option("display.width", 200)
from smartgrid import (config, generation, db, sources, etl, qualite, olap, figures,
                       redis_temps_reel as rt)
config.assurer_dossiers()
print("Projet chargé depuis", config.RACINE)
""")

# =============================================================================
md("""
## 1. Données simulées (option B)

Générateur `generation.py` (NumPy, graine fixe) :

* **4 régions** (Littoral, Atlantique, Ouémé, Borgou), leurs communes (Cotonou, Abomey-Calavi,
  Porto-Novo, Parakou) et **29 quartiers** ;
* **500 compteurs** : 78 % ménages, 15 % commerces, 2 % industries, 5 % administrations,
  7 % posés pendant la période (nouveaux raccordements) ;
* une mesure **toutes les 30 minutes sur 24 mois** (2024 = année N-1, 2025 = année N), avec profils
  de charge par segment, effet de la température, jours fériés béninois, croissance régionale ;
* **météo horaire** par région (saisons des pluies, harmattan au nord) ;
* **tarifs** HP/HC par segment avec une **révision au 1er juillet 2025** (=> SCD type 2) ;
* **anomalies injectées volontairement** : coupures (plus fréquentes dans 7 zones fragiles),
  valeurs manquantes, pics aberrants, kWh négatifs, doublons dans l'archive, **fraudes**
  (chute durable), **pannes** (chute temporaire) et **absences légitimes** (pièges à faux positifs).
  Une *vérité terrain* permet de mesurer ensuite la qualité de la détection.

Les mesures 2024 forment une **archive CSV** (ancien système) ; les mesures 2025 constituent le
**flux des compteurs** destiné à Cassandra.
""")
code("""
donnees = generation.generer(n_compteurs=N_COMPTEURS)
for nom in ["zones", "clients", "compteurs_2025-11-30", "tarifs", "meteo_horaire", "coupures"]:
    print(f"\\n▸ {nom} ({len(donnees[nom]):,} lignes)".replace(",", " "))
    display(donnees[nom].head(3))
""")
code("""
m = donnees["mesures"]
print(f"{len(m):,} mesures demi-horaires, {m.id_compteur.nunique()} compteurs, "
      f"du {m.horodatage.min():%d/%m/%Y} au {m.horodatage.max():%d/%m/%Y}".replace(",", " "))
display(donnees["verite_terrain_anomalies"].type_anomalie.value_counts().rename("anomalies injectées"))
del m
""")

# =============================================================================
md("""
## 2. Partie A – Bases NoSQL opérationnelles

### 2.1 Cassandra : modélisation guidée par les requêtes

Dans Cassandra on conçoit **une table par requête** : la clé de partition doit permettre de lire
la réponse dans **une seule partition**, sans jointure ni parcours du cluster.

| Requête | Table | Clé de partition | Clé de clustering | Justification |
|---|---|---|---|---|
| Q1 courbe de charge d'un compteur pour un jour | `mesures_par_compteur_jour` | `(id_compteur, jour)` | `horodatage ASC` | 48 lignes par partition, taille bornée ; lecture déjà triée |
| Q2 compteurs d'une zone + type de client | `compteurs_par_zone` | `(code_zone)` | `type_client, id_compteur` | une zone = une partition ; filtrage par segment possible |
| Q3 coupures d'un jour dans une région, triées par heure | `coupures_par_region_jour` | `(code_region, jour)` | `heure_debut ASC, id_coupure` | tri chronologique natif, unicité garantie |
| Q4 consommation journalière d'un client sur un mois | `conso_journaliere_par_client` | `(code_client, mois)` | `jour ASC` | agrégat précalculé à l'ingestion, ≤ 31 lignes |

**Pourquoi `(id_compteur, jour)` et pas `id_compteur` seul ?** Avec `id_compteur` seul, toutes les
mesures d'un compteur iraient dans la même partition : 17 520 lignes par an, 175 000 en dix ans, sans
limite. Une partition doit rester petite (recommandation : < 100 Mo et < 100 000 lignes) car elle est
stockée et répliquée d'un bloc sur un même nœud : grosse partition = lectures lentes, compactions et
réparations coûteuses, nœud surchargé (*hotspot*). Le **découpage temporel** (*bucketing* par jour)
borne chaque partition à 48 lignes (~2 Ko) et répartit la charge sur tout le cluster.
""")
code("""
if CASSANDRA_OK:
    from smartgrid import cassandra_store as cs
    session = cs.connecter()
    cs.executer_script(session, "cql/01_schema.cql")
    session.set_keyspace("smartgrid")
    print("Keyspace et tables créés :",
          [r.table_name for r in session.execute(
              "SELECT table_name FROM system_schema.tables WHERE keyspace_name = 'smartgrid'")])
else:
    print("Mode secours : Cassandra indisponible, section ignorée.")
""")
code("""
if CASSANDRA_OK:
    ref = sources.lire_referentiels("2025-12-31")
    print("Q2 - compteurs par zone");  cs.charger_compteurs_par_zone(session, ref["compteurs"], ref["clients"], ref["zones"], ref["types_client"])
    coup = pd.read_csv("data/sources/coupures.csv", parse_dates=["debut", "fin"])
    print("Q3 - coupures 2025");       cs.charger_coupures(session, coup[coup.debut >= config.DEBUT_CASSANDRA], ref["zones"])
    flux = pd.read_csv("data/sources/flux_compteurs_2025.csv", parse_dates=["horodatage"])
    print("Q4 - agrégats journaliers"); cs.charger_conso_journaliere(session, flux, ref["compteurs"])
    print("Q1 - mesures demi-horaires (lots mono-partition, en parallèle)")
    t0 = time.time()
    for mois, bloc in flux.groupby(flux.horodatage.dt.to_period("M")):
        print(f"  {mois} :", end=" ")
        cs.charger_mesures(session, bloc)
    print(f"Chargement Q1 terminé en {time.time() - t0:.0f} s")
    del flux
""")
code("""
if CASSANDRA_OK:
    cs.executer_script(session, "cql/02_insertions_exemple.cql")   # exemples INSERT, BATCH, TTL, DELETE
    print("▸ Q1 - courbe de charge de CPT-00001 le 15/03/2025")
    q1 = cs.q1_courbe_de_charge(session, "CPT-00001", pd.Timestamp("2025-03-15").date())
    display(q1.head(6)); print(len(q1), "lignes (48 demi-heures)")
    ax = q1.plot(x="horodatage", y="kwh", figsize=(9, 2.8), legend=False, title="Q1 - courbe de charge CPT-00001, 15/03/2025")
    ax.set_ylabel("kWh"); ax.figure.savefig("sorties/cassandra_q1.png", bbox_inches="tight")
""")
code("""
if CASSANDRA_OK:
    print("▸ Q2 - compteurs de la zone LIT-AKP00 (Akpakpa) et type de client")
    display(cs.q2_compteurs_zone(session, "LIT-AKP00").head(10))
    jour_q3 = coup[coup.debut >= "2025-01-01"].assign(j=lambda d: d.debut.dt.date) \\
                 .merge(ref["zones"], on="code_zone").groupby(["code_region", "j"]).size().idxmax()
    print(f"▸ Q3 - coupures du {jour_q3[1]} dans la région {jour_q3[0]}, triées par heure")
    display(cs.q3_coupures_region_jour(session, jour_q3[0], jour_q3[1]))
    print("▸ Q4 - consommation journalière du client CL000001 en mars 2025")
    display(cs.q4_conso_client_mois(session, "CL000001", "2025-03").head(8))
""")
md("""
**Preuve que chaque requête ne lit qu'une partition** : la trace Cassandra de Q1, puis le
contre-exemple d'une requête sans clé de partition, que Cassandra refuse.
""")
code("""
if CASSANDRA_OK:
    t = cs.trace_requete(session, "SELECT * FROM mesures_par_compteur_jour WHERE id_compteur = %s AND jour = %s",
                         ("CPT-00001", pd.Timestamp("2025-03-15").date()))
    print(f"Q1 : {t['lignes']} lignes en {t['duree_ms']:.1f} ms côté serveur")
    for e in t["evenements"]:
        if any(k in e.lower() for k in ("partition", "sstable", "memtable", "merged", "read ")):
            print("   ·", e)
    try:
        session.execute("SELECT * FROM mesures_par_compteur_jour WHERE kwh > 5")
    except Exception as e:
        print("\\nRequête sans clé de partition refusée par Cassandra :\\n  ", str(e)[:250])
""")
code("""
if CASSANDRA_OK:
    sh(f"JAVA_HOME={JAVA11} /opt/cassandra/bin/nodetool flush smartgrid")
    stats = sh(f"JAVA_HOME={JAVA11} /opt/cassandra/bin/nodetool tablestats smartgrid.mesures_par_compteur_jour")
    print("Taille des partitions de la table Q1 (nodetool tablestats) :")
    for l in stats.splitlines():
        if any(k in l for k in ("Number of partitions", "partition minimum", "partition maximum", "partition mean", "Space used (live)")):
            print("  ", l.strip())
""")

md("""
### 2.2 Redis : état temps réel du réseau

| Besoin | Structure Redis | Clé | Commandes |
|---|---|---|---|
| Dernière mesure de chaque compteur | **Hash** | `compteur:{id}` | `HSET`, `HGETALL` |
| Alertes de surconsommation gardées 24 h | **String + TTL** | `alerte:surconso:{id}:{HHMM}` | `SET … EX 86400`, `TTL` |
| Top 10 des consommateurs du jour | **Sorted Set** | `top:conso:{date}` | `ZINCRBY`, `ZREVRANGE … WITHSCORES` |
| Coupures en cours par zone | **Compteur atomique** | `coupures:en_cours:{zone}` | `INCR`, `DECR` |

D'abord le script de commandes (`redis/commandes_temps_reel.redis`), puis une **journée rejouée en
accéléré** : les mesures arrivent demi-heure par demi-heure comme en production.
""")
code("""
print(subprocess.run("grep -v '^#' redis/commandes_temps_reel.redis | redis-cli", shell=True,
                     capture_output=True, text=True).stdout)
""")
code("""
r = rt.connecter()
r.flushdb()
flux = pd.read_csv("data/sources/flux_compteurs_2025.csv", parse_dates=["horodatage"])
cpt = pd.read_csv("data/referentiels/compteurs_2025-12-31.csv")
coup = pd.read_csv("data/sources/coupures.csv", parse_dates=["debut", "fin"])

# instant de décembre 2025 où le plus de coupures sont simultanément en cours
dec = coup[coup.debut >= "2025-12-01"]
instants = pd.date_range("2025-12-01", "2025-12-31 23:30", freq="30min")
en_cours = [((dec.debut <= t) & (dec.fin > t)).sum() for t in instants]
instant = instants[int(np.argmax(en_cours))]
jour, heure = f"{instant:%Y-%m-%d}", f"{instant + pd.Timedelta(minutes=30):%H:%M}"

# consommation « habituelle » : médiane des 4 semaines précédentes, par compteur et demi-heure
hist = flux[(flux.horodatage >= instant.normalize() - pd.Timedelta(days=28)) &
            (flux.horodatage < instant.normalize()) & (flux.kwh >= 0)]
habituel = hist.groupby([hist.id_compteur, hist.horodatage.dt.hour * 2 + hist.horodatage.dt.minute // 30]).kwh.median()

res = rt.rejouer_journee(r, flux, cpt, coup, habituel, jour, arret=heure)
print(f"Journée du {jour} rejouée jusqu'à {heure} :", res)
etat = rt.etat_reseau(r, jour)
print("\\n▸ Top 10 des consommateurs du jour (Sorted Set)"); display(etat["top"])
print("▸ Coupures en cours par zone (INCR/DECR) :", etat["coupures_en_cours"])
print(f"▸ {etat['nb_alertes']} alertes de surconsommation actives (TTL 24 h)"); display(etat["alertes"].head())
print("▸ Dernière mesure de CPT-00001 (Hash) :", r.hgetall("compteur:CPT-00001"))
del flux, hist
""")

# =============================================================================
md("""
## 3. Partie B – Entrepôt de données (PostgreSQL, modèle en flocon)

* **Fait_Consommation** – *snapshot périodique* : 1 ligne = 1 compteur × 1 demi-heure ;
  mesures `kwh`, `montant_estime`, `est_heure_pleine` (+ `est_impute`, traçabilité ETL) ;
  **partitionnée par mois** (`PARTITION BY RANGE (id_date)`).
* **Fait_Incidents** – *transactionnel* : 1 ligne = 1 coupure ; `duree_minutes`, `nb_clients_impactes`.
* **Dimensions** : Date (générée par script, jours fériés béninois), Temps (48 demi-heures, tranches,
  HP/HC), **Compteur (SCD 2 sur le statut)**, Client → TypeClient, Zone → Région (flocons),
  **Tarif (SCD 2)**, Météo (rattachée par région, date et heure).
""")
code("""
base = db.Base()
etl.initialiser_entrepot(base)
display(base.df(\"\"\"SELECT table_schema AS schema, table_name AS table_
                    FROM information_schema.tables
                    WHERE table_schema IN ('staging', 'dw', 'etl') ORDER BY 1, 2\"\"\"))
""")

# =============================================================================
md("""
## 4. Partie C – ETL incrémental

Le chargement est **incrémental** : la table `etl.etl_log` mémorise la période de chaque lot ;
un nouveau lot commence au lendemain du **dernier chargement réussi**. On simule trois passages :

1. **Lot 1** (fin novembre 2025) : chargement initial 2024 (archive CSV) + janvier-novembre 2025 (Cassandra) ;
2. **Lot 2** (fin décembre 2025) : seulement décembre 2025, avec un **nouveau référentiel compteurs**
   (changements de statut => nouvelles versions SCD 2) ;
3. **Lot 3** : relancé sans nouvelles données => *rien à charger* (idempotence).

Transformations : doublons, kWh négatifs, valeurs aberrantes (> 6 × médiane locale), grille complète
des 48 demi-heures, interpolation des trous ≤ 2 h, profil moyen au-delà, rattachement météo,
tranche horaire, montant estimé au tarif en vigueur, clés de substitution.
Chargement des faits par **échange de partition** (COPY dans une table de travail puis
`ATTACH PARTITION`) : 4 à 5 fois plus rapide qu'un COPY contrôlant les clés étrangères ligne à ligne.
""")
code("""
if CASSANDRA_OK:
    source_operationnelle = cs.SourceCassandra(session)
else:
    source_operationnelle = sources.SourceFichiers()
traitement = etl.ETL(base, source_operationnelle)
lot1 = traitement.executer_lot("2025-11-30", snapshot_compteurs="2025-11-30")
""")
code("""
lot2 = traitement.executer_lot("2025-12-31", snapshot_compteurs="2025-12-31")
lot3 = traitement.executer_lot("2025-12-31", snapshot_compteurs="2025-12-31")
""")
code("""
display(base.df(\"\"\"SELECT id_lot, periode_debut, periode_fin, statut, lignes_extraites, lignes_rejetees,
                           lignes_imputees, lignes_chargees, incidents_charges, kwh_source, kwh_cible,
                           duree_secondes FROM etl.etl_log ORDER BY id_lot\"\"\"))
display(base.df("SELECT id_lot, controle, valeur, seuil, resultat FROM etl.controle_qualite ORDER BY id_lot"))
""")
md("**Rapport qualité généré automatiquement** (fichier HTML dans `sorties/qualite/`) :")
code("""
display(HTML(open("sorties/qualite/rapport_qualite_lot_01.html", encoding="utf-8").read()
             .split("<body>")[1].split("</body>")[0]))
display(base.df("SELECT motif, count(*) AS lignes FROM etl.rejets GROUP BY motif"))
""")
md("""
### SCD type 2 : démonstration

Le compteur a changé de statut en décembre : le lot 2 a **fermé** l'ancienne version et **ouvert** une
nouvelle. Les mesures antérieures restent rattachées à l'ancienne version : l'historique n'est pas réécrit.
""")
code("""
exemple = base.valeur("SELECT id_compteur FROM dw.dim_compteur GROUP BY id_compteur HAVING count(*) > 1 "
                      "ORDER BY id_compteur LIMIT 1")
display(base.df(f\"\"\"SELECT sk_compteur, id_compteur, statut, date_debut, date_fin, est_courant
                     FROM dw.dim_compteur WHERE id_compteur = '{exemple}' ORDER BY date_debut\"\"\"))
display(base.df(f\"\"\"SELECT c.sk_compteur, c.statut, min(d.date) AS premiere_mesure, max(d.date) AS derniere_mesure,
                            count(*) AS demi_heures
                     FROM dw.fait_consommation f JOIN dw.dim_compteur c USING (sk_compteur)
                     JOIN dw.dim_date d USING (id_date)
                     WHERE c.id_compteur = '{exemple}' AND d.annee_mois = '2025-12' GROUP BY 1, 2 ORDER BY 3\"\"\"))
print("Versions du tarif (révision du 1er juillet 2025) :")
display(base.df("SELECT sk_tarif, code_tarif, prix_kwh_hp, prix_kwh_hc, date_debut, date_fin, est_courant "
                "FROM dw.dim_tarif ORDER BY code_tarif, date_debut"))
""")
md("""
**Que se passerait-il sans SCD 2 sur le tarif ?** Une mise à jour en place (SCD 1) écraserait l'ancien
prix : tout le chiffre d'affaires du 1er semestre 2025 serait recalculé au nouveau prix. Mesure de l'écart :
""")
code("""
display(base.df(\"\"\"
    SELECT round(sum(f.montant_estime) / 1e6, 2) AS ca_s1_2025_reel_mfcfa,
           round(sum(f.kwh * CASE WHEN f.est_heure_pleine THEN tc.prix_kwh_hp ELSE tc.prix_kwh_hc END) / 1e6, 2)
               AS ca_s1_2025_sans_scd2_mfcfa,
           round(100 * (sum(f.kwh * CASE WHEN f.est_heure_pleine THEN tc.prix_kwh_hp ELSE tc.prix_kwh_hc END)
                 / sum(f.montant_estime) - 1), 1) AS surestimation_pct
    FROM dw.fait_consommation f
    JOIN dw.dim_tarif t USING (sk_tarif)
    JOIN dw.dim_tarif tc ON tc.code_tarif = t.code_tarif AND tc.est_courant
    WHERE f.id_date BETWEEN 20250101 AND 20250630\"\"\"))
""")
code("""
display(base.df(\"\"\"SELECT c.relname AS partition, pg_size_pretty(pg_total_relation_size(c.oid)) AS taille,
                           c.reltuples::bigint AS lignes_estimees
                    FROM pg_inherits i JOIN pg_class c ON c.oid = i.inhrelid
                    WHERE i.inhparent = 'dw.fait_consommation'::regclass ORDER BY 1\"\"\").head(26))
""")

# =============================================================================
md("""
## 5. Partie D – Informatique décisionnelle

### 5.1 Indicateurs clés (KPI) 2025 avec objectifs et seuils

Les fiches complètes (définition, formule, source, fréquence, objectif, seuils) sont dans
`docs/fiches_kpi.md` et dans le rapport.
""")
code("""
kpi = base.df(open("sql/kpi/kpi_2025.sql", encoding="utf-8").read())
couleurs = {"VERT": "background-color:#d8f0d2", "ORANGE": "background-color:#fdf0c4", "ROUGE": "background-color:#f9d6d6"}
display(kpi.style.map(lambda v: couleurs.get(v, ""), subset=["statut"]).hide(axis="index"))
""")
md("### 5.2 Analyses OLAP en SQL")
md("**Requête 1 – ROLLUP : consommation par région, zone et mois, sous-totaux et total général (2025)**")
code("""
q1 = olap.executer(base, 1)
display(q1[q1.niveau >= 1])          # sous-totaux zone (1), région (3) et total général (7)
print(len(q1), "lignes au total ; extrait du détail mensuel :"); display(q1[q1.niveau == 0].head(4))
""")
md("**Requête 2 – CUBE : segment de clientèle × tranche horaire. Où et quand se situe la pointe ?**")
code("display(olap.executer(base, 2))")
md("**Requête 3 – CORR : corrélation température / consommation, par segment**")
code("display(olap.executer(base, 3))")
md("**Requête 4 – RANK() OVER (PARTITION BY région) : les 5 zones les plus touchées par les coupures**")
code("display(olap.executer(base, 4))")
md("**Requête 5 – Détection d'anomalies : chute hebdomadaire > 70 % vs moyenne glissante 4 semaines**")
code("""
q5 = olap.executer(base, 5)
print(f"{len(q5)} semaines en alerte, {q5.id_compteur.nunique()} compteurs concernés"); display(q5.head(10))
print("Synthèse par compteur (datamart technique) :")
display(base.df("SELECT * FROM dm_technique.mv_compteurs_suspects ORDER BY anomalie_en_cours DESC, kwh_perdus_estimes DESC"))
""")
md("""
**Qualité de la détection** – comparaison avec la vérité terrain de la simulation (que l'entrepôt
ignore) : le rappel mesure la part des vraies anomalies trouvées, la précision la part des alertes justifiées.
""")
code("""
evaluation, stats_detection = olap.evaluer_detection(base)
display(pd.Series(stats_detection, name="valeur").to_frame())
display(evaluation.groupby("type_anomalie").agg(compteurs=("id_compteur", "count"), detectes=("detecte", "sum")))
""")
md("**Requête 6 – Gains de performance : EXPLAIN ANALYZE avec et sans vue matérialisée, partitions, index**")
code("""
perf, plans = olap.benchmark(base)
display(perf)
print(plans["Requête 1 sur la vue matérialisée"][:1200])
display(Image(str(figures.performance(perf.iloc[:2]))))
""")

md("### 5.3 Figures d'analyse (reprises dans le rapport et les tableaux de bord)")
code("""
for f in (figures.conso_mensuelle(base), figures.profil_horaire(base), figures.effet_meteo(base),
          figures.saidi_zones(base)):
    display(Image(str(f)))
fraude = base.valeur("SELECT id_compteur FROM dm_technique.mv_compteurs_suspects WHERE anomalie_en_cours "
                     "ORDER BY nb_semaines_alerte DESC, kwh_perdus_estimes DESC LIMIT 1")
display(Image(str(figures.exemple_anomalie(base, fraude))))
""")

# =============================================================================
md("""
## 6. Export des livrables

* `livrables/smartgrid_dw.dump` : sauvegarde de l'entrepôt (schémas `dw`, `dm_commercial`,
  `dm_technique`, `etl`) à restaurer dans le PostgreSQL local de Metabase (voir `metabase/README.md`) ;
* `livrables/sorties_smartgrid.zip` : rapports qualité, figures, résultats OLAP en CSV.
""")
code("""
for n in range(1, 6):
    olap.executer(base, n).to_csv(f"sorties/olap_requete_{n}.csv", index=False)
perf.to_csv("sorties/olap_requete_6_performances.csv", index=False)
kpi.to_csv("sorties/kpi_2025.csv", index=False)
sh("PGPASSWORD=postgres pg_dump -h localhost -U postgres -d smartgrid -Fc -Z 6 "
   "-n dw -n dm_commercial -n dm_technique -n etl -f livrables/smartgrid_dw.dump")
sh("cd sorties && zip -qr ../livrables/sorties_smartgrid.zip .")
print(sh("ls -lh livrables"))
try:
    from google.colab import files
    files.download("livrables/smartgrid_dw.dump")
    files.download("livrables/sorties_smartgrid.zip")
except ImportError:
    pass
""")

# =============================================================================
md("""
## 7. Metabase dans Colab : tableaux de bord, lien public et export

Metabase est lancé **dans cette session Colab** :

1. installation de Java 25 et de Metabase ; la base applicative de Metabase (questions, tableaux de bord)
   est stockée dans le PostgreSQL de Colab (base `metabase_app`), ce qui permet de l'exporter ;
2. ouverture d'un **lien public temporaire** (tunnel Cloudflare) à ouvrir dans votre navigateur ;
3. création automatique des **3 tableaux de bord** par `metabase/creer_tableaux_de_bord.py` ;
4. **export** : définition JSON de chaque tableau de bord + sauvegarde de la base Metabase, téléchargées
   dans `livrables/export_metabase.zip`.
""")
code("""
import re, time, urllib.request
if LANCER_METABASE_COLAB:
    print("Installation de Java 25 (Temurin) et de Metabase…")
    sh("mkdir -p /opt/metabase /opt/jre")
    if not os.path.exists("/opt/jre/bin/java"):
        sh("wget -q 'https://api.adoptium.net/v3/binary/latest/25/ga/linux/x64/jre/hotspot/normal/eclipse' "
           "-O /tmp/jre.tgz && tar xzf /tmp/jre.tgz -C /opt/jre --strip-components=1")
    if not os.path.exists("/opt/metabase/metabase.jar"):
        sh("wget -q https://downloads.metabase.com/latest/metabase.jar -O /opt/metabase/metabase.jar")
    if not os.path.exists("/opt/metabase/cloudflared"):
        sh("wget -q https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64 "
           "-O /opt/metabase/cloudflared && chmod +x /opt/metabase/cloudflared")
    print(sh("/opt/jre/bin/java -version 2>&1 | head -1"))
    # base applicative de Metabase dans PostgreSQL (exportable avec pg_dump)
    subprocess.run("sudo -u postgres psql -q -c 'CREATE DATABASE metabase_app;'", shell=True, capture_output=True)
    env_mb = ("MB_JETTY_PORT=3000 MB_DB_TYPE=postgres MB_DB_DBNAME=metabase_app MB_DB_PORT=5432 "
              "MB_DB_USER=postgres MB_DB_PASS=postgres MB_DB_HOST=localhost MB_SITE_LOCALE=fr")
    subprocess.Popen(f"cd /opt/metabase && {env_mb} nohup /opt/jre/bin/java -Xmx3g "
                     "--add-opens java.base/java.nio=ALL-UNNAMED -jar metabase.jar > /tmp/metabase.log 2>&1 &",
                     shell=True)
    # --protocol http2 : le protocole QUIC (UDP) par défaut est souvent bloqué dans Colab
    subprocess.Popen("nohup /opt/metabase/cloudflared tunnel --no-autoupdate --protocol http2 "
                     "--url http://localhost:3000 > /tmp/tunnel.log 2>&1 &", shell=True)
    print("Démarrage de Metabase (2 à 4 minutes)…")
    t0 = time.time()
    while time.time() - t0 < 600:
        try:
            if b'"ok"' in urllib.request.urlopen("http://localhost:3000/api/health", timeout=5).read():
                break
        except Exception:
            pass
        time.sleep(10)
    else:
        print(sh("tail -30 /tmp/metabase.log"))
        raise RuntimeError("Metabase n'a pas démarré (voir le journal ci-dessus)")
    lien = None
    for _ in range(45):
        m = re.search(r"https://[a-z0-9-]+\\.trycloudflare\\.com", open("/tmp/tunnel.log").read())
        if m:
            lien = m.group(0); break
        time.sleep(2)
    # Lien de secours fourni par Colab lui-même (fonctionne dans le navigateur connecté à cette session)
    try:
        from google.colab.output import eval_js
        lien_colab = eval_js("google.colab.kernel.proxyPort(3000)")
    except Exception:
        lien_colab = None
    if lien is None:
        print("Tunnel Cloudflare indisponible, dernières lignes du journal :")
        print(sh("tail -5 /tmp/tunnel.log"))
        lien = lien_colab
    print(f"Metabase prêt en {time.time() - t0:.0f} s")
    print("LIEN PUBLIC (partageable) :", lien)
    print("LIEN COLAB (secours, à ouvrir dans ce navigateur) :", lien_colab)
else:
    print("Metabase dans Colab non demandé (LANCER_METABASE_COLAB = False).")
""")
code("""
if LANCER_METABASE_COLAB:
    r = subprocess.run("python3 metabase/creer_tableaux_de_bord.py --pg-hote localhost",
                       shell=True, capture_output=True, text=True)
    print(r.stdout[-3000:], r.stderr[-2000:])
    print("\\nOuvrir dans le navigateur :", lien)
    print("Identifiants Metabase : admin@smartgrid.bj  /  SmartGrid2025!")
    print("Remplacer http://localhost:3000 par le lien public dans les adresses de tableaux de bord ci-dessus.")
""")
md("""
### Captures automatiques des tableaux de bord

Un navigateur **sans interface** (Chromium piloté par Playwright) s'ouvre **dans Colab**, se connecte à
Metabase sur `localhost:3000` et photographie les trois tableaux de bord, plus le *drill-through* de la vue
opérationnelle (compteur frauduleux sélectionné + courbe de charge du jour comparée à l'habituel).
**Aucun lien public n'est nécessaire.** Les images et un PDF sont ajoutés à l'export Metabase.
""")
code("""
if LANCER_METABASE_COLAB:
    print("Installation de Playwright et de Chromium (1 à 2 minutes)…")
    sh("pip -q install playwright && python -m playwright install --with-deps chromium > /dev/null 2>&1")
    cpt_demo, debut_demo = base.df(
        "SELECT id_compteur, premiere_alerte FROM dm_technique.mv_compteurs_suspects "
        "WHERE anomalie_en_cours ORDER BY nb_semaines_alerte DESC, kwh_perdus_estimes DESC LIMIT 1").iloc[0]
    jour_demo = (pd.Timestamp(debut_demo) + pd.Timedelta(days=2)).strftime("%Y-%m-%d")
    r = subprocess.run(f"python3 metabase/captures_tableaux_de_bord.py --compteur {cpt_demo} --jour {jour_demo}",
                       shell=True, capture_output=True, text=True)
    print(r.stdout, r.stderr[-1500:])
    for f in sorted(os.listdir("sorties/metabase")):
        if f.endswith(".png"):
            print("\\n▸", f); display(Image(f"sorties/metabase/{f}", width=1100))
""")

md("""
### Export Metabase (livrable)

La cellule suivante produit `livrables/export_metabase.zip`, qui contient :

* `metabase/export/*.json` : la définition complète de chaque tableau de bord (cartes, requêtes SQL, filtres,
  disposition) – lisible et versionnable dans Git ;
* `metabase_app.dump` : la sauvegarde de la base applicative de Metabase, restaurable telle quelle
  (`pg_restore -d metabase_app metabase_app.dump`) pour retrouver exactement les tableaux de bord.

**À faire à la main pendant que le lien est actif**, pour le rapport : ouvrir chaque tableau de bord avec le
lien public → menu **⋯ → Exporter en PDF** (ou capture d'écran), et cliquer sur un compteur dans la vue
opérationnelle pour capturer le *drill-through*.
""")
code("""
if LANCER_METABASE_COLAB:
    print(sh("python3 metabase/creer_tableaux_de_bord.py --exporter"))
    sh("PGPASSWORD=postgres pg_dump -h localhost -U postgres -Fc metabase_app -f livrables/metabase_app.dump")
    sh("rm -f livrables/export_metabase.zip && zip -qj livrables/export_metabase.zip metabase/export/*.json "
       "livrables/metabase_app.dump sorties/metabase/*.png sorties/metabase/*.pdf 2>/dev/null || "
       "zip -qj livrables/export_metabase.zip metabase/export/*.json livrables/metabase_app.dump")
    print(sh("ls -lh livrables"))
    try:
        from google.colab import files
        files.download("livrables/export_metabase.zip")
    except ImportError:
        pass
    print("Lien public (actif tant que la session reste ouverte) :", lien)
""")

notebook = {
    "cells": cellules,
    "metadata": {
        "colab": {"provenance": [], "toc_visible": True, "name": "SmartGrid_Analytics_Colab.ipynb"},
        "kernelspec": {"display_name": "Python 3", "name": "python3"},
        "language_info": {"name": "python"},
    },
    "nbformat": 4, "nbformat_minor": 0,
}
sortie = RACINE / "notebooks" / "SmartGrid_Analytics_Colab.ipynb"
sortie.write_text(json.dumps(notebook, ensure_ascii=False, indent=1), encoding="utf-8")
print(f"Notebook écrit : {sortie} ({len(cellules)} cellules)")
