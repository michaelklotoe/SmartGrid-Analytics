# Fiches KPI – SmartGrid Analytics

Chaque indicateur est calculé dans PostgreSQL (`sql/kpi/kpi_2025.sql`, datamarts `dm_commercial` et
`dm_technique`) et affiché dans Metabase. Code couleur : 🟢 vert = objectif atteint, 🟠 orange =
vigilance, 🔴 rouge = action requise.

---

## 1. Consommation totale (MWh)
| Rubrique | Contenu |
|---|---|
| Définition | Énergie totale consommée par l'ensemble des compteurs sur la période |
| Formule | `SUM(kwh) / 1000` |
| Source | `dm_commercial.mv_conso_mensuelle` ← `dw.fait_consommation` |
| Fréquence | Mensuelle (cumul annuel) |
| Décideur / usage | Directeur général – suivi de la demande, dimensionnement des achats d'énergie |
| Objectif cible | Prévision = consommation N-1 × 1,06 (croissance attendue de la demande) |
| Seuils | 🟢 écart à la prévision ≤ 3 % · 🟠 ≤ 6 % · 🔴 > 6 % |

## 2. Variation N / N-1 (%)
| Rubrique | Contenu |
|---|---|
| Définition | Évolution de la consommation par rapport à la même période de l'année précédente |
| Formule | `(Conso N − Conso N-1) / Conso N-1` ; DAX : `DIVIDE([Conso MWh] − [Conso N-1], [Conso N-1])` |
| Source | `dm_commercial.v_kpi_mensuel` (auto-jointure année / année − 1) |
| Fréquence | Mensuelle |
| Décideur / usage | DG – tendance, objectifs annuels ; un excès de croissance signale un risque de saturation du réseau |
| Objectif cible | +6 % |
| Seuils | 🟢 3 % à 10 % · 🟠 0-3 % ou 10-15 % · 🔴 < 0 % ou > 15 % |

## 3. Facteur de pointe
| Rubrique | Contenu |
|---|---|
| Définition | Intensité de la consommation pendant la pointe du soir (18h-22h) rapportée à la moyenne de la journée |
| Formule | `(Conso tranche pointe / nb demi-heures pointe) / (Conso totale / nb demi-heures)` |
| Source | `dm_commercial.mv_profil_horaire` / `mv_conso_mensuelle` (colonnes `kwh_pointe`, `nb_demi_heures_pointe`) |
| Fréquence | Mensuelle |
| Décideur / usage | Directeur technique – dimensionnement des transformateurs et des lignes |
| Objectif cible | ≤ 1,2 |
| Seuils | 🟢 ≤ 1,2 · 🟠 ≤ 1,4 · 🔴 > 1,4 |

## 4. Part heures creuses (%)
| Rubrique | Contenu |
|---|---|
| Définition | Part de la consommation réalisée en heures creuses (22h00-06h00) |
| Formule | `Conso HC / Conso totale` ; DAX : `DIVIDE(CALCULATE([Conso MWh], Dim_Temps[est_heure_pleine] = FALSE()), [Conso MWh])` |
| Source | `dw.fait_consommation.est_heure_pleine` ← `dw.dim_temps` |
| Fréquence | Mensuelle, par segment |
| Décideur / usage | Directeur commercial – efficacité de la tarification HP/HC, ciblage des campagnes heures creuses |
| Objectif cible | ≥ 25 % |
| Seuils | 🟢 ≥ 25 % · 🟠 20-25 % · 🔴 < 20 % |

## 5. SAIDI (minutes / client / an)
| Rubrique | Contenu |
|---|---|
| Définition | Durée moyenne de coupure subie par un client sur la période (*System Average Interruption Duration Index*) |
| Formule | `Σ (durée coupure × clients impactés) / nb clients` |
| Source | `dw.fait_incidents`, `dw.dim_client` via `dm_technique.mv_qualite_service_zone` |
| Fréquence | Mensuelle (cumul annuel), par zone |
| Décideur / usage | Responsable technique – qualité de service, priorisation de la maintenance |
| Objectif cible | ≤ 720 min (12 h) / client / an |
| Seuils | 🟢 ≤ 720 min · 🟠 ≤ 1 200 min · 🔴 > 1 200 min |

## 6. SAIFI (coupures / client / an)
| Rubrique | Contenu |
|---|---|
| Définition | Nombre moyen de coupures subies par un client (*System Average Interruption Frequency Index*) |
| Formule | `Σ clients impactés / nb clients` |
| Source | `dm_technique.mv_qualite_service_zone` |
| Fréquence | Mensuelle (cumul annuel), par zone |
| Décideur / usage | Responsable technique – fréquence des incidents, fiabilité du réseau |
| Objectif cible | ≤ 10 |
| Seuils | 🟢 ≤ 10 · 🟠 ≤ 15 · 🔴 > 15 |

## 7. Taux de compteurs suspects (%)
| Rubrique | Contenu |
|---|---|
| Définition | Part des compteurs actifs dont la consommation hebdomadaire reste inférieure à 30 % de leur référence (moyenne des 4 semaines précédant la chute) |
| Formule | `Compteurs en anomalie en cours / compteurs actifs` |
| Source | `dm_technique.mv_compteurs_suspects` (requête OLAP 5) |
| Fréquence | Hebdomadaire |
| Décideur / usage | Responsable contrôle des pertes – ciblage des contrôles terrain (fraude, panne) |
| Objectif cible | < 2 % |
| Seuils | 🟢 < 2 % · 🟠 ≤ 5 % · 🔴 > 5 % |

## 8. Chiffre d'affaires estimé (M FCFA)
| Rubrique | Contenu |
|---|---|
| Définition | Valeur de l'énergie consommée au tarif en vigueur à la date de la mesure (hors taxes, abonnements, impayés) |
| Formule | `Σ kwh × prix_kwh (HP ou HC selon la tranche)` – prix issu de la version SCD 2 du tarif |
| Source | `dw.fait_consommation.montant_estime` |
| Fréquence | Mensuelle |
| Décideur / usage | DG – pilotage financier, politique tarifaire |
| Objectif cible | CA N-1 × 1,08 |
| Seuils | 🟢 ≥ 100 % de l'objectif · 🟠 ≥ 95 % · 🔴 < 95 % |

---

### Limites communes et fiabilisation
* Les valeurs imputées par l'ETL (≈ 0,7 % des demi-heures) sont incluses ; la colonne `est_impute`
  permet de les exclure pour une analyse de sensibilité.
* SAIDI/SAIFI rapportés à l'ensemble des clients du référentiel, y compris ceux raccordés en cours d'année.
* Le chiffre d'affaires est une **estimation** : il ignore abonnements, taxes, impayés et pertes techniques.
* Le taux de suspects mélange fraudes, pannes et absences légitimes : c'est une liste de **contrôles à faire**,
  pas un constat de fraude.
