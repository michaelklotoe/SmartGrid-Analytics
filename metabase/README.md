# Metabase : tableaux de bord et export

## Solution retenue : Metabase dans Google Colab (aucune installation sur le PC)

La section 7 du notebook (`LANCER_METABASE_COLAB = True`, valeur par défaut) :
1. installe Java 25 et Metabase dans la session Colab, avec sa base applicative dans PostgreSQL (`metabase_app`) ;
2. affiche un **lien public temporaire** `https://….trycloudflare.com` (actif tant que la session Colab est ouverte) ;
3. crée automatiquement les 3 tableaux de bord ;
4. télécharge **`export_metabase.zip`** (livrable « export Metabase ») : JSON de chaque tableau de bord +
   `metabase_app.dump` (sauvegarde restaurable de Metabase).

Identifiants : `admin@smartgrid.bj` / `SmartGrid2025!`. Pendant que le lien est actif : menu **⋯ → Exporter en
PDF** sur chaque tableau de bord, et captures d'écran pour le rapport.

Pour retrouver les tableaux de bord plus tard dans une nouvelle session Colab : relancer *Tout exécuter*
(les tableaux de bord sont recréés à l'identique, les données étant déterministes).

---

## Variante : Metabase sous Ubuntu avec Docker (poste avec ≥ 4 Go de RAM)

Metabase remplace Power BI (Power BI Desktop n'existe que sous Windows). Il fonctionne sous Ubuntu,
dans Docker. Le script `creer_tableaux_de_bord.py` crée **automatiquement** les 3 tableaux de bord
(stratégique, tactique, opérationnel) à partir de l'entrepôt.

## Prérequis
* Ubuntu avec **Docker** et le plugin **docker compose** :
  ```bash
  sudo apt update && sudo apt install -y docker.io docker-compose-v2
  sudo usermod -aG docker $USER   # puis fermer la session et se reconnecter
  ```
* 4 Go de RAM conseillés (Metabase est limité à 1 Go de mémoire Java dans `docker-compose.yml`).
* Le fichier **`smartgrid_dw.dump`** téléchargé à la fin du notebook Colab (section 6).

## Étapes

```bash
# 1. Se placer dans le dépôt cloné et y déposer la sauvegarde de l'entrepôt
cd smartgrid-analytics
mkdir -p livrables && cp ~/Téléchargements/smartgrid_dw.dump livrables/

# 2. Démarrer PostgreSQL + Metabase (1er démarrage de Metabase : 2 à 4 minutes)
docker compose --profile bi up -d

# 3. Restaurer l'entrepôt dans le PostgreSQL du conteneur (environ 3 à 8 minutes)
docker compose exec -T postgres pg_restore -U postgres -d smartgrid --no-owner /livrables/smartgrid_dw.dump

# 4. Créer automatiquement les 3 tableaux de bord
python3 metabase/creer_tableaux_de_bord.py
```

Le script affiche les liens des tableaux de bord. Ouvrir **http://localhost:3000**, se connecter avec
`admin@smartgrid.bj` / `SmartGrid2025!` (modifiable avec `--email` et `--mot-de-passe`).

> Dans le script, l'hôte PostgreSQL vu **par Metabase** est `postgres` (nom du service Docker),
> et non `localhost`. Si Metabase tourne hors Docker, passer `--pg-hote localhost`.

## Contenu des tableaux de bord

| Tableau de bord | Public | Visuels | Filtres |
|---|---|---|---|
| 1 · Vue stratégique | Direction générale | 4 jauges KPI (variation N/N-1, CA vs objectif, SAIDI en min/client, taux de suspects) avec code couleur, évolution mensuelle N/N-1, carte des quartiers, CA par région | Région, segment |
| 2 · Vue tactique | Commercial et technique | Profil de charge par demi-heure et segment, facteur de pointe, consommation par tranche, effet météo (nuage de points), part HC par segment, classement des zones SAIDI/SAIFI | Région, Segment |
| 3 · Vue opérationnelle | Contrôle des pertes | Nb de compteurs en anomalie, énergie non facturée, suspects par zone, liste des compteurs (cliquable), historique journalier, courbe de charge du jour (drill-through) | Zone, Compteur, Jour |

Les **titres sont des messages** calculés à partir des données au moment de la création
(ex. « La pointe du soir représente 23 % de la consommation en 4 heures »).

**Drill-through** : dans la vue opérationnelle, cliquer sur un identifiant de compteur de la liste
renseigne le filtre « Compteur » ; l'historique et la courbe de charge de ce compteur s'affichent.
Le filtre « Jour » choisit la journée de la courbe de charge.

## Export (livrable « export Metabase »)
```bash
python3 metabase/creer_tableaux_de_bord.py --exporter          # JSON des tableaux de bord dans metabase/export/
docker compose exec -T postgres pg_dump -U postgres -Fc metabase_app > livrables/metabase_app.dump
```
* `metabase/export/*.json` : définition complète de chaque tableau de bord (cartes, SQL, disposition) ;
* `metabase_app.dump` : base applicative de Metabase (restaurable telle quelle) ;
* pour le rapport : dans chaque tableau de bord, menu **⋯ → Exporter en PDF**.

## Si un visuel ne s'affiche pas comme prévu
Les versions de Metabase évoluent ; si une option de mise en forme n'est pas reconnue, le visuel reste
affiché avec la mise en forme par défaut. On peut le corriger à la main : ouvrir la carte → **Visualisation**.
Si le clic sur un compteur ne filtre pas : modifier le tableau de bord → icône ⚡ de la carte « liste » →
colonne `id_compteur` → *Mettre à jour un filtre* → *Compteur*.

## Arrêter / relancer
```bash
docker compose --profile bi stop      # arrêt (les données sont conservées)
docker compose --profile bi start     # relance
docker compose --profile bi down -v   # suppression complète (volumes compris)
```

