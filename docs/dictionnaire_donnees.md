# Dictionnaire de données – entrepôt SmartGrid (schéma `dw`)

Conventions : `id_*` = clé de substitution entière (ou clé « intelligente » pour la date),
`sk_*` = clé de substitution d'une dimension historisée (SCD 2), `code_*` = clé naturelle métier.
Les montants sont en **FCFA**, l'énergie en **kWh**.

## Tables de faits

### `dw.fait_consommation` — snapshot périodique
Grain : **1 compteur × 1 demi-heure**. Partitionnée par mois (`PARTITION BY RANGE (id_date)`),
une partition `fait_consommation_AAAA_MM` par mois. Clé primaire `(id_date, id_temps, sk_compteur)`.

| Colonne | Type | Description | Origine / règle |
|---|---|---|---|
| id_date | int | Jour de la mesure (AAAAMMJJ), FK → dim_date, clé de partition | horodatage de la mesure |
| id_temps | smallint | Demi-heure 0-47, FK → dim_temps | heure × 2 + minute / 30 |
| sk_compteur | int | Version du compteur **en vigueur à la date de la mesure** (SCD 2) | dim_compteur, date_debut ≤ jour ≤ date_fin |
| id_client | int | Client titulaire, FK → dim_client | référentiel compteurs → clients |
| id_zone | int | Zone de raccordement, FK → dim_zone | référentiel compteurs |
| sk_tarif | int | Version du tarif en vigueur à la date (SCD 2) | dim_tarif |
| id_meteo | int | Relevé météo de la région, même date et même heure | dim_meteo |
| **kwh** | numeric(12,4) | Énergie consommée pendant la demi-heure (≥ 0) | Cassandra / archive, nettoyée |
| **montant_estime** | numeric(14,2) | kwh × prix HP ou HC du tarif en vigueur | calcul ETL |
| **est_heure_pleine** | boolean | Vrai de 06h00 à 22h00 | dim_temps |
| est_impute | boolean | Vrai si la valeur a été reconstituée (interpolation ou profil) | ETL |
| id_lot | int | Lot ETL ayant chargé la ligne, FK logique → etl.etl_log | ETL |

### `dw.fait_incidents` — fait transactionnel
Grain : **1 coupure**.

| Colonne | Type | Description |
|---|---|---|
| id_incident | serial | Clé de substitution |
| code_coupure | text | Identifiant source (dimension dégénérée), unique |
| id_date, id_temps | int, smallint | Jour et demi-heure de début |
| id_zone | int | Zone touchée |
| horodatage_debut / _fin | timestamp | Début et fin de la coupure |
| **duree_minutes** | int | Durée de la coupure |
| **nb_clients_impactes** | int | Nombre de clients privés d'électricité |
| cause | text | Orage, surcharge transformateur, défaut câble, délestage… |
| id_lot | int | Lot ETL |

## Dimensions

| Table | Grain | Colonnes principales | Remarques |
|---|---|---|---|
| `dim_date` | 1 jour (2023-2026) | id_date (AAAAMMJJ), date, jour, jour_semaine, nom_jour, semaine, annee_iso, id_semaine, debut_semaine, mois, nom_mois, annee_mois, trimestre, libelle_trimestre, annee, jour_ouvre, jour_ferie, libelle_ferie, saison | Générée par `dw.generer_dim_date()` ; fériés béninois (fêtes religieuses mobiles approximées) |
| `dim_temps` | 1 demi-heure (48 lignes) | id_temps, heure_debut, heure_fin, heure, minute, libelle, tranche (Nuit 22h-6h, Matin 6h-9h, Journée 9h-18h, Pointe du soir 18h-22h), ordre_tranche, est_heure_pleine, periode_tarifaire | Statique, créée par le DDL |
| `dim_compteur` | 1 version de compteur | sk_compteur, id_compteur, modele (type 1), date_pose, **statut (type 2)**, date_debut, date_fin (9999-12-31 si courante), est_courant | Index unique : une seule version courante par compteur |
| `dim_client` | 1 client | id_client, code_client, nom_client, id_type_client → dim_type_client, id_zone → dim_zone, puissance_souscrite_kva, telephone, date_creation | SCD type 1 (MERGE) |
| `dim_type_client` | 1 segment | id_type_client, code_segment (MEN, COM, IND, ADM), segment | Flocon |
| `dim_zone` | 1 quartier | id_zone, code_zone, quartier, commune, id_region → dim_region, latitude, longitude | Flocon (hiérarchie Région → Zone) |
| `dim_region` | 1 département | id_region, code_region, nom_region, chef_lieu, latitude, longitude | 4 lignes |
| `dim_tarif` | 1 version de tarif | sk_tarif, code_tarif, libelle, code_segment, prix_kwh_hp, prix_kwh_hc, date_effet, date_debut, date_fin, est_courant | SCD 2 : révision au 01/07/2025 |
| `dim_meteo` | 1 région × 1 heure | id_meteo, id_region, id_date, heure, temperature (°C), humidite (%), precipitations_mm, categorie (Pluvieux, Harmattan, Très chaud, Chaud, Modéré, Frais) | Rattachée aux faits par (région, date, heure) |

## Pilotage ETL (schéma `etl`)

| Table | Contenu |
|---|---|
| `etl_log` | Un lot = id_lot, période chargée (periode_debut, periode_fin), statut (EN_COURS, SUCCES, ECHEC, RIEN_A_CHARGER), volumes extraits / rejetés / imputés / chargés, kWh source et cible, durée, message |
| `controle_qualite` | Résultat de chaque contrôle par lot : valeur, seuil, OK / ALERTE / KO, détail |
| `rejets` | Valeurs écartées (doublon, valeur_negative, valeur_aberrante) avec compteur, horodatage, kWh |

## Datamarts (vues matérialisées)

| Objet | Grain | Usage |
|---|---|---|
| `dm_commercial.v_consommation` | vue sur les faits + libellés | modèle sémantique « à plat » |
| `dm_commercial.mv_conso_mensuelle` | mois × zone × segment | KPI, ROLLUP, carte, CA |
| `dm_commercial.mv_profil_horaire` | année × région × segment × demi-heure × type de jour | profil de charge, pointe |
| `dm_commercial.mv_conso_meteo_jour` | jour × région × segment | effet météo |
| `dm_commercial.v_kpi_mensuel` | mois | KPI mensuels avec N-1 |
| `dm_technique.mv_qualite_service_zone` | mois × zone | SAIDI, SAIFI |
| `dm_technique.mv_conso_journaliere_compteur` | jour × compteur | historique (drill-through) |
| `dm_technique.mv_conso_hebdo_compteur` | semaine × compteur | moyenne glissante 4 semaines |
| `dm_technique.mv_compteurs_suspects` | compteur | liste de contrôle des pertes |
