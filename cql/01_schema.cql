-- =============================================================================
-- SmartGrid Analytics - Cassandra : modélisation guidée par les requêtes
-- Une table par requête (Q1 à Q4). Pas de jointure : les données sont dupliquées
-- (dénormalisées) pour que chaque requête lise UNE seule partition.
-- =============================================================================

-- Mono-nœud (Colab / poste étudiant) : SimpleStrategy, facteur de réplication 1.
-- En production : NetworkTopologyStrategy, RF = 3 par datacenter, cohérence LOCAL_QUORUM.
CREATE KEYSPACE IF NOT EXISTS smartgrid
  WITH replication = {'class': 'SimpleStrategy', 'replication_factor': 1};

USE smartgrid;

-- -----------------------------------------------------------------------------
-- Q1 : courbe de charge d'un compteur pour une journée donnée
--   Clé de partition composite (id_compteur, jour) : 1 partition = 1 compteur x 1 jour
--   = 48 lignes (~2 Ko). Taille bornée et identique pour toutes les partitions.
--   Clé de clustering horodatage ASC : les 48 mesures sont stockées triées sur disque,
--   la courbe est lue dans l'ordre sans tri.
--   Avec id_compteur seul, la partition grossirait sans limite (17 520 lignes/an,
--   175 000 en 10 ans) : partition « large », lecture et compaction coûteuses,
--   charge mal répartie. Le découpage temporel (bucketing) évite ce problème.
--   TimeWindowCompactionStrategy : adaptée aux séries temporelles écrites une fois.
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS mesures_par_compteur_jour (
    id_compteur text,
    jour        date,
    horodatage  timestamp,
    kwh         double,
    tension     double,
    PRIMARY KEY ((id_compteur, jour), horodatage)
) WITH CLUSTERING ORDER BY (horodatage ASC)
  AND compaction = {'class': 'TimeWindowCompactionStrategy',
                    'compaction_window_unit': 'DAYS', 'compaction_window_size': 30};

-- -----------------------------------------------------------------------------
-- Q2 : liste des compteurs d'une zone avec leur type de client
--   Partition = zone (quelques dizaines à quelques milliers de compteurs : borné).
--   Clustering (type_client, id_compteur) : résultat trié par segment, et on peut
--   aussi filtrer un segment précis sans ALLOW FILTERING :
--   ... WHERE code_zone = ? AND type_client = 'Commerce'
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS compteurs_par_zone (
    code_zone   text,
    type_client text,
    id_compteur text,
    code_client text,
    nom_client  text,
    modele      text,
    statut      text,
    quartier    text,
    commune     text,
    PRIMARY KEY ((code_zone), type_client, id_compteur)
) WITH CLUSTERING ORDER BY (type_client ASC, id_compteur ASC);

-- -----------------------------------------------------------------------------
-- Q3 : coupures survenues un jour donné dans une région, triées par heure
--   Partition (code_region, jour) : on lit d'un coup toutes les coupures du jour.
--   Clustering (heure_debut ASC, id_coupure) : tri chronologique natif ; id_coupure
--   garantit l'unicité si deux coupures commencent à la même minute.
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS coupures_par_region_jour (
    code_region         text,
    jour                date,
    heure_debut         timestamp,
    id_coupure          text,
    heure_fin           timestamp,
    code_zone           text,
    quartier            text,
    duree_minutes       int,
    nb_clients_impactes int,
    cause               text,
    PRIMARY KEY ((code_region, jour), heure_debut, id_coupure)
) WITH CLUSTERING ORDER BY (heure_debut ASC, id_coupure ASC);

-- -----------------------------------------------------------------------------
-- Q4 : consommation journalière d'un client sur un mois
--   Partition (code_client, mois) : 28 à 31 lignes, une seule partition par requête.
--   Table d'agrégats alimentée à l'ingestion (on précalcule plutôt que d'agréger
--   48 x 31 mesures à chaque lecture).
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS conso_journaliere_par_client (
    code_client text,
    mois        text,          -- 'AAAA-MM'
    jour        date,
    kwh_total   double,
    kwh_hp      double,
    kwh_hc      double,
    nb_mesures  int,
    PRIMARY KEY ((code_client, mois), jour)
) WITH CLUSTERING ORDER BY (jour ASC);
